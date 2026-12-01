---
name: team-productivity
description: Compare an engineering team's delivery across two or more periods using GitHub (commits, lines, pull requests, reviews) and Linear (issues created and completed). By default it compares the last 30 days with the 30 days before; any dates on request. Use when someone asks how the team is doing, wants a productivity, delivery or engineering metrics report, wants to measure the effect of AI coding tools or a process change, or asks to compare months, quarters or custom date ranges. Reports the team as a whole, never per person.
---

# Team productivity

Build a report that compares what a team delivered in one period with another, from the history in GitHub and, when the team uses it, Linear. The numbers come from two scripts in `scripts/` (in the folder that holds this file, called `<skill-dir>` below); your job is to settle the question, check the setup, run them, and write a short report that says what changed and how far the numbers can be trusted.

Write the report and every message in the user's language. The script output is in English; translate the metric names.

## 1. Settle the question

Ask only for what is missing, all in one message, and offer the default for each item.

- **Periods.** Default: the last 30 days (ending today) against the 30 days before. Accept any dates: "this month" is the 1st to today, compared with the same days of the previous month; "Q3 vs Q2" are calendar quarters; "every month since January" is one period per month. For "how did it evolve since X", use one long period: when it covers 20 weeks or more, the script finds the weeks where the level changed. Periods go oldest first; labels are free text in the user's language.
- **GitHub owner.** The organization (or user) whose repositories hold the team's work. If the current folder is a git repository, suggest the owner of `git remote get-url origin`. Optionally a list of repositories.
- **Linear team.** Call the Linear `list_teams` tool; if there is a single team, use it; otherwise ask which ones. Skip Linear if the user does not use it.
- **Who is the team.** Default: everyone who committed, except bots. If the organization holds other teams or receives outside contributions, ask for the team's members and write them to `<out>/authors.txt`, one regular expression per line matching each person's name, email and GitHub login (for example `jane|jane@acme.com|janedoe`). Ask whether the person running the report should be left out (managers often want their own commits out of the count); use `--exclude` for that.

## 2. Check the setup

Run these checks before anything else, and fix or report what fails using `references/setup.md`:

```bash
git --version && python3 --version && gh --version
gh auth status
gh repo list <owner> --limit 1
```

For Linear, two things can be available, and one is enough:

- **The Linear MCP server:** a tool whose name ends in `list_issues` and contains `linear` (for example `mcp__linear__list_issues` or `mcp__plugin_linear_linear__list_issues`).
- **A read-only API key:** `test -n "$LINEAR_API_KEY" && echo set`. Never print the key or ask the user to paste it into the conversation.

If neither is there, show the user the steps in `references/setup.md` (the MCP server is the simplest; the key is faster for busy teams) and stop the Linear part. If one source is missing, offer to go on with the other one and say in the report which source was left out.

## 3. GitHub

```bash
python3 <skill-dir>/scripts/github_activity.py --owner <owner> \
  --period "<label>:<YYYY-MM-DD>:<YYYY-MM-DD>" --period "<label>:<YYYY-MM-DD>:<YYYY-MM-DD>" \
  [--authors <out>/authors.txt] [--exclude "<regex>"] [--repos a,b] [--task-prefixes ENG,OPS] \
  --out <out>
```

- Without `--period` it uses the default 30 + 30 days. Use an output folder such as `./team-productivity-<today>`.
- Pass `--task-prefixes` with the Linear team keys (from `list_teams`), so commits that cite `eng-123` in a branch name or message count as citing a task.
- The first run makes a bare clone of every repository with a push since shortly before the first period (cached in `~/.cache/team-productivity/repos/`), which can take several minutes for a large organization; later runs only fetch what changed. Run it in the background and tell the user it is the first sync.
- Long periods (a year or more) make the pull request search slow; `--no-prs` skips it when the user only wants commits.
- Read the table it prints and `<out>/summary.json`. If lines look absurd for the team's size, a few files are probably vendored or generated code: find them, tell the user, and rerun with `--skip-sync --ignore-paths "<regex>"`.

## 4. Linear

The script counts the issues; never count them yourself. "First day" below is the first day of the oldest period.

**With the API key (fast at any volume).** Find the team keys with `--list-teams` (or the MCP `list_teams` tool), then:

```bash
python3 <skill-dir>/scripts/linear_activity.py --api --team <KEY> [--team <KEY>] \
  --pages <out>/linear --github <out>/summary.json
```

**Through the MCP server (no key).** For each team, call `list_issues` with `team`, `limit: 250`, `includeArchived: true` and `orderBy: "createdAt"`, twice:

1. `createdAt: "<first day>"` with `fields: ["createdAt"]`: issues created since then.
2. `completedAt: "<first day>"` with `fields: ["createdAt", "startedAt", "completedAt"]`: issues completed since then.

Follow `cursor` while `hasNextPage` is true. After each page, append its issues to `<out>/linear/<team>.tsv`, one line per issue: `ID CREATED STARTED COMPLETED`, separated by spaces, `-` for an empty value, timestamps cut to the minute (`TSE-42 2026-11-30T17:13 - -`). Copy the values exactly. An issue that appears in both queries can be written twice; the script counts it once.

Each page is long, and copying it takes time. If a query still has more pages after the second one, stop and tell the user: the team has more issues in the period than the MCP path handles well. Offer the API key (setup in `references/setup.md`) or, if they prefer, go on page by page.

Then:

```bash
python3 <skill-dir>/scripts/linear_activity.py --pages <out>/linear --github <out>/summary.json
```

With `--github` it uses the same periods as the GitHub report and adds the share of completed issues that some commit cites. Without GitHub, pass the same `--period` values instead.

## 5. Write the report

Start with the answer, then the table, then how to read it. Every number comes from the script output; do not compute new ones by hand beyond simple differences.

```markdown
**<One sentence with the main measure and its change, e.g. "The team made 1,077 commits in the last 30 days, about the same as the 30 days before (+1%).">**
<One short paragraph: what else moved, and whether the other measures agree with the main one.>

| | <period A: dates> | <period B: dates> | change |
|---|---|---|---|
<Delivery: commits, commits per week, people with commits, days with commits, commits per person-day, median commit size, product lines without the 5 largest commits>
<Pull requests: opened, merged, median hours to merge, with human review, with changes requested>
<Quality and cost: share of lines in tests, feat/fix commits with tests, reverts, commits marked as made with AI, commits off hours>
<Linear: issues created, completed, completed per created, median days started to completed, completed issues cited by a commit>

**How to read it.** <Two to four points from references/metrics.md that apply to these numbers.>

**Method.** <Exact dates of each period; owner and number of repositories scanned; who counted as the team; Linear teams; anything left out and why.>
```

Pick the rows that matter for the question; drop rows that are empty for this team (for example "feat/fix with tests" when the team does not use conventional commit prefixes). Before writing "How to read it", read `references/metrics.md`: it says what each measure means and which cross-checks to run (did commits get smaller? did the number of people change? do completed issues just follow created issues?).

Offer to save the report as a Markdown file in the output folder.

## Rules

- **Team only.** Never show, rank or compare numbers per person, even if asked, and do not name people when explaining a change. Say why in one sentence: per-person counts reward slicing work thin and punish the work that leaves no commit (review, investigation, helping others), and the team reads these reports. Offer team-level cuts instead (by repository, by type of work, by Linear project).
- **Short windows are noisy.** In a 30-day comparison, holidays, vacations, an incident or one large project can move any number by 20% or more. Call a change real only when several measures move together, and suggest a longer range when the user wants a trend.
- **No invented facts.** If a number is missing (a source failed, a metric is empty), say so instead of estimating it.
