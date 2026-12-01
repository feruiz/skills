#!/usr/bin/env python3
"""Compare a team's GitHub activity across periods: commits, lines, pull requests and quality signals.

Usage:
  python3 github_activity.py --owner ORG [--owner ORG2]
      [--period LABEL:YYYY-MM-DD:YYYY-MM-DD ...]   (default: last 30 days vs the 30 days before)
      [--authors FILE] [--exclude REGEX ...] [--repos NAME,NAME]
      [--task-prefixes KEY,KEY] [--out DIR] [--repos-dir DIR] [--skip-sync] [--no-prs]

The report is always about the team as a whole. The script never writes numbers per person.

Who counts as the team:
  * with --authors FILE: one regular expression per line, matched against each commit's author
    name and email, and against each pull request author's login and name (for example
    `jane|jane@company.com|janegh`). Everyone else is ignored.
  * without it: every author except bots and automation. In repositories that receive outside
    contributions this also counts outsiders, so pass --authors there.
  * --exclude REGEX removes matching people in both cases (for example the person running the report).

What it does:
  1. Lists the owner's repositories with the GitHub CLI (`gh`), skips forks, archived repositories
     and repositories with no push since shortly before the first period, and keeps a bare clone of
     each one in a cache, with every branch and the branch behind every pull request
     (refs/pull/*/head), so commits that were later squashed or rebased still count.
  2. Reads `git log --all --numstat`. Keeps commits by the team, counts each commit once (by hash)
     and drops merge commits and the commits GitHub creates when someone merges or squashes a pull
     request in the web interface (committer noreply@github.com), because they repeat work already
     counted. A commit belongs to the period of its author date.
  3. Counts lines added plus removed, skipping generated files (lockfiles, build output, JSON, SVG,
     CSV, snapshots), and splits them into product, test, documentation and infrastructure by path.
  4. Reads the team's pull requests in each period with the GitHub search API (unless --no-prs).
  5. Writes summary.json, weekly.csv and monthly.csv to --out and prints a comparison table.
     When the whole range covers 20 weeks or more, it also finds the two weeks that best split the
     weekly series into three levels (the change points).

Requires: git, gh (logged in, with read access to the repositories), Python 3.9+.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

NOISE = re.compile(
    r'(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|go\.sum|\.lock$|\.lockb$|'
    r'\.min\.(js|css)$|(^|/)(dist|build|out|vendor|node_modules|\.next|coverage)/|'
    r'\.snap$|\.svg$|\.map$|generated|\.csv$|\.json$)', re.I)
TEST = re.compile(r'(^|/)(tests?|__tests__|spec|e2e)/|\.(test|spec)\.|_test\.(go|py)$|(^|/)test_[^/]+\.py$', re.I)
DOC = re.compile(r'\.(md|mdx|txt|rst)$', re.I)
INFRA = re.compile(r'(\.tf$|\.tfvars$|\.ya?ml$|Dockerfile|(^|/)\.github/|\.sh$|serverless)', re.I)
BOT = re.compile(r'\[bot\]|^(dependabot|renovate|github-actions|semantic-release|snyk|greenkeeper)\b', re.I)
AI_TRAILER = re.compile(r'@anthropic\.com|cursoragent@cursor\.com|\+copilot@users\.noreply|\bcopilot\b|devin-ai|'
                        r'\bcodex\b|\baider\b|\bgemini\b|\bjules\b|\bwindsurf\b|\bcline\b', re.I)
AI_AUTHOR_NAMES = {'claude', 'copilot', 'codex', 'devin', 'jules', 'cursor agent', 'aider'}
AI_REVIEWERS = {'copilot', 'copilot-pull-request-reviewer', 'coderabbitai', 'claude', 'devin-ai-integration', 'gemini-code-assist'}
CONVENTIONAL = re.compile(r'^(\w+)(\([^)]*\))?!?:')
GENERIC_KEY = re.compile(r'\b([A-Z][A-Z0-9]{1,9})-(\d{1,6})\b')
NOT_TASK = {'UTF', 'SHA', 'ISO', 'RFC', 'CVE', 'GHSA', 'ES', 'TLS', 'SSL', 'HTTP', 'X', 'PR', 'MD5', 'AES', 'RSA'}
SEP, END, FIELD = '\x1e', '\x1f', '\x1d'
FORMAT = f'{SEP}%H{FIELD}%P{FIELD}%an{FIELD}%ae{FIELD}%aI{FIELD}%ce{FIELD}%s{FIELD}%(trailers:key=Co-authored-by,valueonly,separator=%x2C){FIELD}%b{END}'
MAP_MARGIN_DAYS = 90  # task references are read this far before the first period


def run(*cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors='replace', check=False)
    return r.returncode, r.stdout, r.stderr


def parse_period(text):
    label, start, end = text.rsplit(':', 2)
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    if e < s:
        sys.exit(f'period {label!r} ends before it starts')
    return {'label': label, 'start': s, 'end': e, 'days': (e - s).days + 1}


def default_periods(today):
    cur_start = today - dt.timedelta(days=29)
    prev_end = cur_start - dt.timedelta(days=1)
    return [
        {'label': 'previous 30 days', 'start': prev_end - dt.timedelta(days=29), 'end': prev_end, 'days': 30},
        {'label': 'last 30 days', 'start': cur_start, 'end': today, 'days': 30},
    ]


# ---------------------------------------------------------------- repositories

def list_repos(owner, since, only):
    code, out, err = run('gh', 'repo', 'list', owner, '--limit', '2000', '--json', 'name,pushedAt,isFork,isArchived')
    if code != 0:
        sys.exit(f'gh repo list {owner} failed: {err.strip()}')
    names = []
    for r in json.loads(out):
        if only and r['name'] not in only:
            continue
        if r['isFork'] or (r['pushedAt'] or '')[:10] < since.isoformat():
            continue
        names.append(r['name'])
    return sorted(names)


def sync_repo(owner, name, path):
    if not os.path.isdir(path):
        code, _, err = run('gh', 'repo', 'clone', f'{owner}/{name}', path, '--', '--bare', '--quiet')
        if code != 0:
            return f'{name}: clone failed ({err.strip()[:120]})'
    run('git', '-C', path, 'fetch', '--quiet', 'origin',
        '+refs/heads/*:refs/heads/*', '+refs/pull/*/head:refs/pull/*/head')
    return None


def sync(owner, names, repos_dir):
    os.makedirs(repos_dir, exist_ok=True)
    print(f'syncing {len(names)} repositories of {owner} into {repos_dir} ...', file=sys.stderr)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for problem in pool.map(lambda n: sync_repo(owner, n, os.path.join(repos_dir, n + '.git')), names):
            if problem:
                print('  warning:', problem, file=sys.stderr)


# ---------------------------------------------------------------- commits

def kind(path):
    if TEST.search(path):
        return 'test'
    if DOC.search(path):
        return 'docs'
    if INFRA.search(path):
        return 'infra'
    return 'product'


class Team:
    def __init__(self, authors, exclude):
        self.authors, self.exclude = authors, exclude

    def who(self, name, email):
        """With an authors file, the line that matches is the person; otherwise None."""
        for i, a in enumerate(self.authors):
            if a.search(name) or a.search(email):
                return f'author-line-{i}'
        return None

    def has(self, *names):
        names = [n for n in names if n]
        if any(BOT.search(n) for n in names):
            return False
        if any(x.search(n) for x in self.exclude for n in names):
            return False
        if self.authors:
            return any(a.search(n) for a in self.authors for n in names)
        return True


def task_keys(text, prefixes):
    if prefixes:
        return {f'{p.upper()}-{n}' for p, n in prefixes.findall(text)}
    return {f'{p}-{n}' for p, n in GENERIC_KEY.findall(text) if p not in NOT_TASK}


def read_commits(repo_paths, team, since, prefixes):
    seen, keys = {}, {}
    for path in repo_paths:
        code, out, _ = run('git', '-C', path, 'log', '--all', f'--since={since.isoformat()}',
                           f'--format={FORMAT}', '--numstat')
        if code != 0:
            continue
        for chunk in out.split(SEP)[1:]:
            head, _, stats = chunk.partition(END)
            sha, parents, name, email, date, committer, subject, coauthors, body = head.split(FIELD, 8)
            when = dt.datetime.fromisoformat(date)
            for k in task_keys(subject + '\n' + body, prefixes):
                if k not in keys or when.date() < keys[k]:
                    keys[k] = when.date()
            if sha in seen or ' ' in parents.strip() or committer == 'noreply@github.com':
                continue
            if not team.has(name, email):
                continue
            lines, touches_test = defaultdict(int), False
            for row in stats.strip().splitlines():
                parts = row.split('\t')
                if len(parts) != 3:
                    continue
                if TEST.search(parts[2]):
                    touches_test = True
                if parts[0] == '-' or NOISE.search(parts[2]):
                    continue
                lines[kind(parts[2])] += int(parts[0]) + int(parts[1])
            m = CONVENTIONAL.match(subject)
            ai_author = name.strip().lower() in AI_AUTHOR_NAMES or bool(AI_TRAILER.search(email))
            seen[sha] = {
                'day': when.date(),
                'off_hours': when.weekday() >= 5 or when.hour < 8 or when.hour >= 19,
                'who': (name.strip().lower(), email.strip().lower()),
                'person': team.who(name, email),
                'ai_author': ai_author,
                'lines': lines,
                'total': sum(lines.values()),
                'type': m.group(1).lower() if m else None,
                'revert': subject.startswith('Revert "') or (m is not None and m.group(1).lower() == 'revert'),
                'touches_test': touches_test,
                'task': bool(task_keys(subject + '\n' + body, prefixes)),
                'ai': ai_author or bool(AI_TRAILER.search(coauthors)),
                'repo': os.path.basename(path),
            }
    return list(seen.values()), keys


def people(commits):
    """Group name/email pairs that share a name or an email; return a key per commit."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for c in commits:
        n, e = c['who']
        parent[find('n:' + n)] = find('e:' + e)
    return [c['person'] or find('e:' + c['who'][1]) for c in commits]


def pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def median(values):
    return round(statistics.median(values), 1) if values else None


def commit_metrics(commits, ids, period):
    sel = [(c, i) for c, i in zip(commits, ids) if period['start'] <= c['day'] <= period['end']]
    cs = [c for c, _ in sel]
    n, weeks = len(cs), period['days'] / 7
    humans = {i for c, i in sel if not c['ai_author']}
    person_days = {(i, c['day']) for c, i in sel if not c['ai_author']}
    lines = {k: sum(c['lines'][k] for c in cs) for k in ('product', 'test', 'docs', 'infra')}
    total = sum(lines.values())
    top5 = set(id(c) for c in sorted(cs, key=lambda c: c['total'], reverse=True)[:5])
    featfix = [c for c in cs if c['type'] in ('feat', 'fix')]
    return {
        'commits': n,
        'commits_per_week': round(n / weeks, 1),
        'active_people': len(humans),
        'person_days_with_commit': len(person_days),
        'commits_per_person_day': round(n / len(person_days), 2) if person_days else None,
        'median_commit_lines': median([c['total'] for c in cs]),
        'lines_total': total,
        'lines_product': lines['product'],
        'lines_test': lines['test'],
        'lines_docs': lines['docs'],
        'lines_infra': lines['infra'],
        'product_lines_without_top5_commits': sum(c['lines']['product'] for c in cs if id(c) not in top5),
        'pct_lines_test': pct(lines['test'], total),
        'pct_commits_revert': pct(sum(c['revert'] for c in cs), n),
        'feat_fix_commits': len(featfix),
        'pct_feat_fix_with_tests': pct(sum(c['touches_test'] for c in featfix), len(featfix)),
        'pct_commits_citing_task': pct(sum(c['task'] for c in cs), n),
        'pct_commits_marked_ai': pct(sum(c['ai'] for c in cs), n),
        'pct_commits_off_hours': pct(sum(c['off_hours'] for c in cs), n),
        'repos_with_commits': len({c['repo'] for c in cs}),
    }


# ---------------------------------------------------------------- pull requests

PR_QUERY = '''
query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: %d, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        id createdAt mergedAt
        repository { isFork }
        author { __typename login ... on User { name } }
        %s
      }
    }
  }
}'''
REVIEWS = 'reviews(first: 30) { nodes { state author { __typename login } } }'


def search_prs(scope, qualifier, start, end):
    q = f'{scope} is:pr {qualifier}:{start.isoformat()}..{end.isoformat()}'
    query = PR_QUERY % ((50, REVIEWS) if qualifier == 'created' else (100, ''))
    found, cursor = [], None
    while True:
        args = ['gh', 'api', 'graphql', '-f', f'query={query}', '-f', f'q={q}']
        if cursor:
            args += ['-f', f'cursor={cursor}']
        code, out, err = run(*args)
        if code != 0:
            raise RuntimeError(err.strip()[:200])
        data = json.loads(out)['data']['search']
        if data['issueCount'] > 1000 and start < end:
            mid = start + (end - start) // 2
            return search_prs(scope, qualifier, start, mid) + search_prs(scope, qualifier, mid + dt.timedelta(days=1), end)
        found += [n for n in data['nodes'] if n]
        if not data['pageInfo']['hasNextPage']:
            return found
        cursor = data['pageInfo']['endCursor']


def is_bot(actor):
    return actor['__typename'] == 'Bot' or actor['login'].endswith('[bot]') or actor['login'].lower() in AI_REVIEWERS


def pr_metrics(scopes, team, period):
    jobs = [(s, q) for s in scopes for q in ('created', 'merged')]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda j: (j[1], search_prs(j[0], j[1], period['start'], period['end'])), jobs))
    opened, merged = {}, {}
    for qualifier, prs in results:
        bucket = opened if qualifier == 'created' else merged
        for pr in prs:
            a = pr.get('author')
            if not a or pr['repository']['isFork'] or a['__typename'] == 'Bot':
                continue
            if team.has(a['login'], a.get('name')):
                bucket[pr['id']] = pr
    reviewed = bot_reviewed = changes = 0
    for pr in opened.values():
        others = [r for r in pr['reviews']['nodes'] if r['author'] and r['author']['login'] != pr['author']['login']]
        reviewed += any(not is_bot(r['author']) for r in others)
        bot_reviewed += any(is_bot(r['author']) for r in others)
        changes += any(r['state'] == 'CHANGES_REQUESTED' for r in others)
    hours = [(dt.datetime.fromisoformat(p['mergedAt'].replace('Z', '+00:00')) -
              dt.datetime.fromisoformat(p['createdAt'].replace('Z', '+00:00'))).total_seconds() / 3600
             for p in merged.values()]
    n = len(opened)
    return {
        'prs_opened': n,
        'prs_merged': len(merged),
        'median_hours_to_merge': median(hours),
        'pct_prs_human_review': pct(reviewed, n),
        'pct_prs_bot_review': pct(bot_reviewed, n),
        'pct_prs_changes_requested': pct(changes, n),
    }


# ---------------------------------------------------------------- series and output

def change_points(values):
    """Two cuts that minimise the squared error of a three-level step fit."""
    pre, pre2 = [0.0], [0.0]
    for v in values:
        pre.append(pre[-1] + v)
        pre2.append(pre2[-1] + v * v)

    def sse(a, b):
        s = pre[b] - pre[a]
        return pre2[b] - pre2[a] - s * s / (b - a)

    n = len(values)
    return min(((i, j) for i in range(4, n - 8) for j in range(i + 4, n - 4)),
               key=lambda c: sse(0, c[0]) + sse(c[0], c[1]) + sse(c[1], n))


def write_series(path, buckets):
    keys = ['commits', 'product', 'test', 'docs', 'infra']
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['period'] + keys)
        for k in sorted(buckets):
            w.writerow([k] + [buckets[k][x] for x in keys])


COUNTS = {'commits', 'active_people', 'person_days_with_commit', 'lines_total', 'lines_product', 'lines_test',
          'lines_docs', 'lines_infra', 'product_lines_without_top5_commits', 'feat_fix_commits',
          'repos_with_commits', 'prs_opened', 'prs_merged'}
SCALE_FREE = {'active_people', 'repos_with_commits'}


def change(metric, a, b, days_a, days_b):
    if a is None or b is None:
        return ''
    if metric.startswith('pct_'):
        return f'{b - a:+.1f} pp'
    if metric in COUNTS and metric not in SCALE_FREE and days_a != days_b:
        a, b = a / days_a, b / days_b
    if a == 0:
        return 'new' if b else ''
    return f'x{b / a:.2f} ({100 * (b - a) / a:+.0f}%)'


def table(periods, metrics):
    labels = [p['label'] for p in periods]
    head = '| metric | ' + ' | '.join(f"{p['label']} ({p['start']} to {p['end']})" for p in periods)
    head += ' | change |' if len(periods) >= 2 else ' |'
    rows = [head, '|' + '---|' * (len(periods) + 1 + (len(periods) >= 2))]
    for m in metrics[labels[0]]:
        vals = [metrics[l].get(m) for l in labels]
        row = f'| {m} | ' + ' | '.join('n/a' if v is None else f'{v:,}' for v in vals)
        if len(periods) >= 2:
            row += ' | ' + change(m, vals[-2], vals[-1], periods[-2]['days'], periods[-1]['days'])
        rows.append(row + ' |')
    return '\n'.join(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--owner', '--org', action='append', required=True, help='GitHub organization or user (repeatable)')
    p.add_argument('--period', action='append', help='LABEL:YYYY-MM-DD:YYYY-MM-DD, oldest first (repeatable)')
    p.add_argument('--today', help='date treated as today for the default periods (YYYY-MM-DD)')
    p.add_argument('--authors', help='file with one regular expression per team member')
    p.add_argument('--exclude', action='append', default=[], help='regular expression of people to leave out')
    p.add_argument('--repos', help='comma-separated repository names to restrict to')
    p.add_argument('--ignore-paths', help='regular expression of file paths to leave out of the line counts (vendored code)')
    p.add_argument('--task-prefixes', help='comma-separated tracker keys, e.g. ENG,OPS (matched in any case)')
    p.add_argument('--out', default='team-productivity-out')
    p.add_argument('--repos-dir', help='folder holding the <repo>.git clones (single owner only)')
    p.add_argument('--skip-sync', action='store_true', help='use the clones already in the cache')
    p.add_argument('--no-prs', action='store_true', help='skip the pull request search')
    a = p.parse_args()

    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    periods = [parse_period(x) for x in a.period] if a.period else default_periods(today)
    first = min(x['start'] for x in periods)
    last = max(x['end'] for x in periods)
    map_since = first - dt.timedelta(days=MAP_MARGIN_DAYS)
    only = set(a.repos.split(',')) if a.repos else None
    prefixes = None
    if a.task_prefixes:
        alts = '|'.join(re.escape(x.strip()) for x in a.task_prefixes.split(',') if x.strip())
        prefixes = re.compile(rf'\b({alts})-(\d{{1,6}})\b', re.I)
    authors = []
    if a.authors:
        with open(a.authors) as f:
            authors = [re.compile(l.strip(), re.I) for l in f if l.strip() and not l.startswith('#')]
    team = Team(authors, [re.compile(x, re.I) for x in a.exclude])
    global NOISE
    if a.ignore_paths:
        NOISE = re.compile(f'{NOISE.pattern}|{a.ignore_paths}', re.I)
    if a.repos_dir and len(a.owner) > 1:
        sys.exit('--repos-dir works with a single --owner')

    cache = os.path.join(os.environ.get('XDG_CACHE_HOME', os.path.expanduser('~/.cache')), 'team-productivity', 'repos')
    repo_paths, scopes = [], []
    for owner in a.owner:
        repos_dir = a.repos_dir or os.path.join(cache, owner)
        if a.skip_sync:
            names = sorted(d[:-4] for d in os.listdir(repos_dir) if d.endswith('.git') and (not only or d[:-4] in only))
        else:
            names = list_repos(owner, map_since, only)
            sync(owner, names, repos_dir)
        repo_paths += [os.path.join(repos_dir, n + '.git') for n in names if os.path.isdir(os.path.join(repos_dir, n + '.git'))]
        if only:
            scopes += [' '.join(f'repo:{owner}/{n}' for n in sorted(only)[i:i + 5]) for i in range(0, len(only), 5)]
        else:
            code, out, _ = run('gh', 'api', f'users/{owner}', '--jq', '.type')
            scopes.append(f"{'org' if out.strip() == 'Organization' else 'user'}:{owner}")

    commits, keys = read_commits(repo_paths, team, map_since, prefixes)
    ids = people(commits)
    metrics, notes = {}, []
    for per in periods:
        metrics[per['label']] = commit_metrics(commits, ids, per)
    if not a.no_prs:
        print('searching pull requests ...', file=sys.stderr)

        def prs_for(per):
            try:
                return per, pr_metrics(scopes, team, per), None
            except RuntimeError as e:
                return per, None, str(e)

        with ThreadPoolExecutor(max_workers=2) as pool:
            for per, found, error in pool.map(prs_for, periods):
                if found:
                    metrics[per['label']].update(found)
                else:
                    notes.append(f"pull requests skipped for {per['label']}: {error}")
    if len({x['days'] for x in periods}) > 1:
        notes.append('periods have different lengths: the change column compares counts per day')

    weeks, months = defaultdict(lambda: defaultdict(int)), defaultdict(lambda: defaultdict(int))
    for c in commits:
        if first <= c['day'] <= last:
            for b in (weeks[(c['day'] - dt.timedelta(days=c['day'].weekday())).isoformat()], months[c['day'].strftime('%Y-%m')]):
                b['commits'] += 1
                for k, v in c['lines'].items():
                    b[k] += v
    os.makedirs(a.out, exist_ok=True)
    write_series(os.path.join(a.out, 'weekly.csv'), weeks)
    write_series(os.path.join(a.out, 'monthly.csv'), months)

    trend = None
    d = first - dt.timedelta(days=first.weekday())
    week_keys = []
    while d <= last:
        week_keys.append(d.isoformat())
        d += dt.timedelta(days=7)
    series = [weeks[k]['commits'] if k in weeks else 0 for k in week_keys]
    if len(series) >= 20:
        i, j = change_points(series)
        avg = lambda s: round(sum(s) / len(s), 1)
        trend = {'change_point_weeks': [week_keys[i], week_keys[j]],
                 'average_commits_per_week': [avg(series[:i]), avg(series[i:j]), avg(series[j:])]}

    summary = {
        'generated_at': dt.datetime.now().isoformat(timespec='seconds'),
        'owners': a.owner,
        'periods': [{**x, 'start': x['start'].isoformat(), 'end': x['end'].isoformat()} for x in periods],
        'team': {'mode': 'authors file' if authors else 'everyone except bots', 'excluded_patterns': a.exclude},
        'repositories_scanned': len(repo_paths),
        'metrics': metrics,
        'trend': trend,
        'notes': notes,
        'task_keys_first_seen': {k: v.isoformat() for k, v in sorted(keys.items())},
    }
    with open(os.path.join(a.out, 'summary.json'), 'w') as f:
        json.dump(summary, f, indent=1)

    print(f"Owners: {', '.join(a.owner)} | repositories scanned: {len(repo_paths)} | team: {summary['team']['mode']}")
    print(table(periods, metrics))
    if trend:
        w, v = trend['change_point_weeks'], trend['average_commits_per_week']
        print(f'\nChange points: weeks of {w[0]} and {w[1]}. Average commits per week: {v[0]}, {v[1]}, {v[2]}.')
    for n in notes:
        print('note:', n)
    print(f'\nFiles: {os.path.abspath(a.out)}/summary.json, weekly.csv, monthly.csv')


if __name__ == '__main__':
    main()
