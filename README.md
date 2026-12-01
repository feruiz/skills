# Skills

Agent skills for [Claude Code](https://claude.com/claude-code) by [Felipe Ruiz](https://feruiz.com). [Leia em português](README.pt-BR.md).

| Skill | What it does |
|---|---|
| [team-productivity](skills/team-productivity) | Compares what an engineering team delivered in two or more periods, from GitHub and Linear. |

## Install

As a plugin (updates with `/plugin marketplace update`):

```
/plugin marketplace add feruiz/skills
/plugin install team-productivity@feruiz-skills
```

Or copy a single skill into your personal skills folder:

```bash
git clone https://github.com/feruiz/skills.git ~/src/feruiz-skills
ln -s ~/src/feruiz-skills/skills/team-productivity ~/.claude/skills/team-productivity
```

## team-productivity

Ask Claude how the team is doing, and it compares the last 30 days with the 30 days before, from the team's GitHub history and Linear issues. Any dates work: "compare Q3 with Q2", "this month so far against last month", "every month since January", "how did we change since March 2025?".

It grew out of [Measuring the impact of AI on an engineering team](https://feruiz.com/cases/ai-team-productivity), where the same counting showed a team going from 70 to 579 commits a month after it adopted Claude Code, in two clear steps. The skill turns that one-off study into something any team can run.

**What it measures.** Commits (the main measure), the people and days behind them, the size of a typical commit, lines of product code, tests, documentation and infrastructure, pull requests and their reviews, reverts, commits made with an AI agent, work outside office hours, and, from Linear, issues created and completed and how long they took. Over a long range it also finds the weeks where the level of work changed.

**How it reads them.** Every measure moves with the way a team records its work: asking for daily deliveries makes more, smaller commits; moving to pull requests multiplies pull requests; writing more issues makes more issues get closed. The report checks for those effects before it calls a change real, and says so when 30 days are too short to tell.

**Team only.** The report never shows numbers per person. Per-person counts reward slicing work thin, punish the work that leaves no commit (reviews, investigation, helping others), and the team will read the report.

**What it needs.**

- Claude Code, `git`, Python 3.9+ and the GitHub CLI (`gh`) logged in with read access to the repositories. No GitHub MCP server is needed: the script reads the history of every branch and pull request directly.
- For Linear, the [Linear MCP server](https://linear.app/docs/mcp) (`/plugin install linear@claude-plugins-official`, then `/mcp` to log in) or, for teams with many issues, a read-only Linear API key in `LINEAR_API_KEY`.

The skill checks all of this before it starts and tells you what is missing. Step-by-step setup: [setup.md](skills/team-productivity/references/setup.md). What each number means: [metrics.md](skills/team-productivity/references/metrics.md).

**Privacy.** The scripts run on your machine. Repositories are cloned into `~/.cache/team-productivity/`, and only the totals (and, through the Linear MCP server, the issue keys and dates) go into the conversation with Claude.

**Running the scripts without Claude.** Both scripts work on their own; `--help` lists the options.

```bash
python3 skills/team-productivity/scripts/github_activity.py --owner my-org --out report
python3 skills/team-productivity/scripts/linear_activity.py --api --team ENG --pages report/linear --github report/summary.json
```

## License

MIT
