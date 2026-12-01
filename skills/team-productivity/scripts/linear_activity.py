#!/usr/bin/env python3
"""Compare a team's Linear issues across periods: created, completed and how long they took.

Usage:
  python3 linear_activity.py --pages DIR [--api --team KEY ...] [--github SUMMARY.json]
                             [--period LABEL:YYYY-MM-DD:YYYY-MM-DD ...] [--out DIR]

Two ways to get the issues:
  * --api --team KEY: reads them from Linear's API with a read-only personal API key in the
    LINEAR_API_KEY environment variable, and saves them as pages in DIR. Fast at any volume.
  * Without --api: DIR already holds what the Linear MCP `list_issues` tool returned for two queries
    per team, both starting at the first day of the oldest period (createdAt = that day, and
    completedAt = that day), every page. Each file is either a response saved as it came (`*.json`,
    with an "issues" list) or compact lines (`*.tsv`): `ID CREATED STARTED COMPLETED`, separated by
    spaces or tabs, `-` for an empty value, timestamps cut to the minute (2026-11-30T17:13).
Issues that show up in more than one file are counted once.

With --github, the periods come from the GitHub summary (so both reports use the same dates) and
the report adds the share of completed issues that some commit cites by its key (for example ENG-123).
Without it and without --period, it compares the last 30 days with the 30 days before.

The report is about the team as a whole. The script never writes numbers per person.
"""
import argparse
import datetime as dt
import glob
import json
import os
import statistics
import sys
import urllib.request

API = 'https://api.linear.app/graphql'
API_QUERY = """
query($filter: IssueFilter!, $after: String) {
  issues(filter: $filter, first: 250, after: $after, includeArchived: true) {
    nodes { identifier createdAt startedAt completedAt }
    pageInfo { hasNextPage endCursor }
  }
}"""


def parse_period(text):
    label, start, end = text.rsplit(':', 2)
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    return {'label': label, 'start': s, 'end': e, 'days': (e - s).days + 1}


def default_periods(today):
    cur_start = today - dt.timedelta(days=29)
    prev_end = cur_start - dt.timedelta(days=1)
    return [
        {'label': 'previous 30 days', 'start': prev_end - dt.timedelta(days=29), 'end': prev_end, 'days': 30},
        {'label': 'last 30 days', 'start': cur_start, 'end': today, 'days': 30},
    ]


def ts(value):
    if not value or value == '-':
        return None
    t = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def api_call(query, variables):
    key = os.environ.get('LINEAR_API_KEY')
    if not key:
        sys.exit('LINEAR_API_KEY is not set (see references/setup.md)')
    body = json.dumps({'query': query, 'variables': variables}).encode()
    req = urllib.request.Request(API, body, {'Content-Type': 'application/json', 'Authorization': key})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    if data.get('errors'):
        sys.exit(f"Linear API error: {data['errors'][0].get('message')}")
    return data['data']


def list_teams():
    for t in api_call('{ teams(first: 250) { nodes { key name } } }', {})['teams']['nodes']:
        print(f"{t['key']}\t{t['name']}")


def fetch_api(teams, since, pages_dir):
    """Save every issue of the teams created or completed since `since` as JSON pages."""
    os.makedirs(pages_dir, exist_ok=True)
    for team in teams:
        for field in ('createdAt', 'completedAt'):
            flt = {'team': {'key': {'eqIgnoreCase': team}}, field: {'gte': since.isoformat()}}
            after, page = None, 0
            while True:
                conn = api_call(API_QUERY, {'filter': flt, 'after': after})['issues']
                page += 1
                rows = [{'id': n['identifier'], 'createdAt': n['createdAt'], 'startedAt': n['startedAt'],
                         'completedAt': n['completedAt']} for n in conn['nodes']]
                with open(os.path.join(pages_dir, f'{team}-{field}-{page:03d}.json'), 'w') as f:
                    json.dump({'issues': rows}, f)
                if not conn['pageInfo']['hasNextPage']:
                    break
                after = conn['pageInfo']['endCursor']


def read_rows(path):
    if path.endswith('.json'):
        with open(path) as f:
            data = json.load(f)
        return data.get('issues', []) if isinstance(data, dict) else data
    rows = []
    with open(path) as f:
        for line in f:
            parts = line.split()
            if not parts or parts[0].startswith('#'):
                continue
            parts += ['-'] * (4 - len(parts))
            rows.append({'id': parts[0], 'createdAt': parts[1], 'startedAt': parts[2], 'completedAt': parts[3]})
    return rows


def load(pages_dir):
    issues = {}
    files = sorted(glob.glob(os.path.join(pages_dir, '*.json')) + glob.glob(os.path.join(pages_dir, '*.tsv')))
    if not files:
        sys.exit(f'no *.json or *.tsv pages in {pages_dir}')
    for path in files:
        for row in read_rows(path):
            key = row.get('id') or row.get('identifier')
            if key:
                merged = issues.setdefault(key, {})
                merged.update({k: v for k, v in row.items() if v not in (None, '-')})
    return issues, len(files)


def median(values):
    return round(statistics.median(values), 1) if values else None


def pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def metrics(issues, period, task_keys):
    def inside(value):
        t = ts(value)
        return t is not None and period['start'] <= t.date() <= period['end']

    created = [i for i in issues.values() if inside(i.get('createdAt'))]
    done = [i for i in issues.values() if inside(i.get('completedAt'))]
    cycle = [(ts(i['completedAt']) - ts(i['startedAt'])).total_seconds() / 86400 for i in done if i.get('startedAt')]
    lead = [(ts(i['completedAt']) - ts(i['createdAt'])).total_seconds() / 86400 for i in done if i.get('createdAt')]
    out = {
        'issues_created': len(created),
        'issues_completed': len(done),
        'completed_per_created': round(len(done) / len(created), 2) if created else None,
        'median_days_started_to_completed': median(cycle),
        'median_days_created_to_completed': median(lead),
    }
    if task_keys is not None:
        with_commit = sum(1 for i in done if (i.get('id') or '').upper() in task_keys
                          and task_keys[(i.get('id') or '').upper()] <= period['end'])
        out['pct_completed_cited_by_a_commit'] = pct(with_commit, len(done))
    return out


def change(metric, a, b, days_a, days_b):
    if a is None or b is None:
        return ''
    if metric.startswith('pct_'):
        return f'{b - a:+.1f} pp'
    if metric.startswith('issues_') and days_a != days_b:
        a, b = a / days_a, b / days_b
    if a == 0:
        return 'new' if b else ''
    return f'x{b / a:.2f} ({100 * (b - a) / a:+.0f}%)'


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pages', help='folder with the saved list_issues responses')
    p.add_argument('--list-teams', action='store_true', help='print the team keys visible to LINEAR_API_KEY and stop')
    p.add_argument('--api', action='store_true', help='fetch the issues with LINEAR_API_KEY instead')
    p.add_argument('--team', action='append', default=[], help='Linear team key for --api (repeatable)')
    p.add_argument('--github', help='summary.json written by github_activity.py')
    p.add_argument('--period', action='append', help='LABEL:YYYY-MM-DD:YYYY-MM-DD, oldest first (repeatable)')
    p.add_argument('--today', help='date treated as today for the default periods (YYYY-MM-DD)')
    p.add_argument('--out', help='folder for linear.json (default: the --pages folder)')
    a = p.parse_args()
    if a.list_teams:
        return list_teams()
    if not a.pages:
        p.error('--pages is required')

    task_keys = None
    if a.github:
        with open(a.github) as f:
            gh = json.load(f)
        task_keys = {k: dt.date.fromisoformat(v) for k, v in gh.get('task_keys_first_seen', {}).items()}
    if a.period:
        periods = [parse_period(x) for x in a.period]
    elif a.github:
        periods = [{**x, 'start': dt.date.fromisoformat(x['start']), 'end': dt.date.fromisoformat(x['end'])} for x in gh['periods']]
    else:
        periods = default_periods(dt.date.fromisoformat(a.today) if a.today else dt.date.today())

    first = min(x['start'] for x in periods)
    if a.api:
        if not a.team:
            sys.exit('--api needs at least one --team KEY')
        fetch_api(a.team, first, a.pages)
    issues, n_files = load(a.pages)
    oldest = min((ts(i['createdAt']).date() for i in issues.values() if i.get('createdAt')), default=None)
    result = {x['label']: metrics(issues, x, task_keys) for x in periods}
    notes = []
    if oldest and oldest > first:
        notes.append(f'the oldest issue created is from {oldest}, after the first period starts ({first}): '
                     'check that every page of the createdAt query was saved')
    if len({x['days'] for x in periods}) > 1:
        notes.append('periods have different lengths: the change column compares counts per day')

    out_dir = a.out or a.pages
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'linear.json'), 'w') as f:
        json.dump({'periods': [{**x, 'start': x['start'].isoformat(), 'end': x['end'].isoformat()} for x in periods],
                   'pages_read': n_files, 'issues_read': len(issues), 'metrics': result, 'notes': notes}, f, indent=1)

    labels = [x['label'] for x in periods]
    print(f'Linear: {len(issues)} issues read from {n_files} pages')
    head = '| metric | ' + ' | '.join(f"{x['label']} ({x['start']} to {x['end']})" for x in periods)
    print(head + (' | change |' if len(periods) >= 2 else ' |'))
    print('|' + '---|' * (len(periods) + 1 + (len(periods) >= 2)))
    for m in result[labels[0]]:
        vals = [result[l].get(m) for l in labels]
        row = f'| {m} | ' + ' | '.join('n/a' if v is None else f'{v:,}' for v in vals)
        if len(periods) >= 2:
            row += ' | ' + change(m, vals[-2], vals[-1], periods[-2]['days'], periods[-1]['days'])
        print(row + ' |')
    for n in notes:
        print('note:', n)


if __name__ == '__main__':
    main()
