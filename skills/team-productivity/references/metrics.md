# What each measure means and how to read it

The scripts report the team as a whole. A period's numbers only mean something next to another period's, and no single measure is enough: each one moves with the way the team records its work. The cross-checks below are how you tell a real change from a change in habits.

## GitHub (`github_activity.py`)

| Measure | Definition |
|---|---|
| `commits` | Commits by the team whose author date falls in the period, each counted once across all branches and pull request branches. Merge commits and the commits GitHub creates when a pull request is merged or squashed in the web interface are left out, because they repeat work already counted. |
| `commits_per_week` | Commits divided by the period's length in weeks. Use it to compare periods of different lengths. |
| `active_people` | People with at least one commit. With an authors file, each line is one person; without it, names and emails that appear together are merged, so the number is approximate. Commits made by an AI agent as author are not people. |
| `person_days_with_commit` | Distinct pairs of person and day with at least one commit. |
| `commits_per_person_day` | Commits divided by person-days. |
| `median_commit_lines` | Median of lines added plus removed per commit, without generated files. |
| `lines_*` | Lines added plus removed, without generated files (lockfiles, build output, JSON, SVG, CSV, snapshots, minified files), split by path into product, test, docs (Markdown and text) and infra (Terraform, YAML, Dockerfiles, CI, shell). |
| `product_lines_without_top5_commits` | Product lines without the five largest commits of the period. A handful of commits (reformatting, vendored libraries, line-ending changes) can hold more lines than everything else together. |
| `pct_lines_test` | Share of counted lines in test files. |
| `pct_commits_revert` | Share of commits that revert another (`Revert "..."` or a `revert:` prefix). |
| `feat_fix_commits`, `pct_feat_fix_with_tests` | Commits whose message starts with `feat` or `fix` (conventional commits), and the share of them that touch a test file. Empty when the team does not use these prefixes. |
| `pct_commits_citing_task` | Share of commits whose message cites a task key (for example `ENG-123`). With `--task-prefixes`, only those keys, in any case. |
| `pct_commits_marked_ai` | Share of commits with an AI agent as author or as `Co-authored-by` (Claude, Copilot, Cursor, Codex, Devin, Aider, Gemini and others). |
| `pct_commits_off_hours` | Share of commits on weekends or before 8:00 or after 19:00, in the author's own time zone. |
| `repos_with_commits` | Repositories with at least one commit by the team. |
| `prs_opened` | Pull requests opened by the team in the period (bots left out). |
| `prs_merged`, `median_hours_to_merge` | Pull requests merged in the period, and the median time from opening to merge. |
| `pct_prs_human_review` | Share of the opened pull requests with at least one review by a person other than the author. |
| `pct_prs_bot_review` | Share with at least one review by a bot or AI reviewer. |
| `pct_prs_changes_requested` | Share with at least one review that requested changes. GitHub does not let authors request changes on their own pull request. |

When the whole range covers 20 weeks or more, the script also prints the two **change points**: the weeks that best split the weekly commit series into three flat levels, with the average of each level. They are found by the data, not by the calendar, so they are a fair way to check whether a change happened when you think it did (the arrival of a tool, a new process, a new manager).

## Linear (`linear_activity.py`)

| Measure | Definition |
|---|---|
| `issues_created` | Issues of the chosen teams created in the period. |
| `issues_completed` | Issues completed in the period (canceled issues are not completed). |
| `completed_per_created` | Completed divided by created. Near 1 means the team closes about what comes in. |
| `median_days_started_to_completed` | For completed issues that were started, the median time from start to completion. |
| `median_days_created_to_completed` | The same, from creation. |
| `pct_completed_cited_by_a_commit` | Share of the completed issues whose key appears in some commit made up to the end of the period. Needs `--github`. |

## Cross-checks before you call a change real

1. **Commits are the main measure, but they move with habits.** Asking for small daily deliveries changes how work is recorded. Check `median_commit_lines`: if commits went up and the median commit got smaller by a similar factor, the team may be cutting the same work into more pieces. If the median stayed or grew, the rise is not slicing.
2. **Did the team change size?** If `active_people` changed, compare `person_days_with_commit` and `commits_per_person_day` instead of totals. More person-days with the same commits per day means more days of committed work (often a process change); more commits per person-day means more output on each working day.
3. **Pull requests follow habits.** A team that moves from pushing straight to the main branch to opening a pull request for everything will show many more pull requests without delivering more. A pull request can also be any size, so it is a poor unit of work. Use pull requests for review and speed, not volume.
4. **Lines are skewed by a few huge commits.** Read `product_lines_without_top5_commits` before `lines_total`. If the totals look absurd for the team's size, find the files behind them (vendored libraries, generated assets) and rerun with `--ignore-paths`.
5. **Completed issues follow created issues.** If someone started writing many more issues, more issues get closed, partly because more of the work is now recorded as issues. Compare `completed_per_created`, and look for batch closures (many issues closed in a few days at the end of a project).
6. **Work that leaves no commit.** Security triage, investigation, design, reviews and planning produce few commits. A drop in commits in a period full of that work is not a drop in effort. `pct_completed_cited_by_a_commit` helps show how much of the tracked work produced code.
7. **Quality signals are signals, not proof.** More lines in tests, more feat/fix commits with tests, fewer reverts and more reviews with requested changes all point to more care. Tests are also the cheapest lines for an AI agent to write, so a higher test share alone does not prove the code got better. The honest claim is usually "no sign that the code got worse".
8. **AI marks depend on configuration.** `pct_commits_marked_ai` only counts commits whose tool adds a co-author line; some tools and settings do not. A lower share does not mean less AI use.
9. **Off-hours work is a cost.** A rise in `pct_commits_off_hours` can mean people are working later or on weekends. Mention it next to any rise in volume.
10. **Short windows are noisy.** Thirty days hold one or two holidays, someone's vacation, an incident or the end of a project. A change under about 20% in a 30-day comparison is usually noise unless several measures agree. For a trend, use a long range and the change points.
