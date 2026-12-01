# Setup

The GitHub part runs a script on your machine, so it needs Claude Code (the terminal app, the desktop app's Code tab or an IDE extension). The Linear part uses the Linear MCP server or, for busy teams, a read-only Linear API key.

## GitHub: git, Python and the GitHub CLI

The script reads the full history of every branch and pull request branch, which is too much for an MCP server, so it uses `git` and the GitHub CLI (`gh`) directly. No GitHub MCP server is needed.

1. Install the tools if `git --version`, `python3 --version` (3.9 or newer) or `gh --version` fails:
   - Arch Linux: `sudo pacman -S git python github-cli`
   - Debian or Ubuntu: `sudo apt install git python3 gh`
   - macOS: `brew install git python gh`
   - Windows: `winget install Git.Git Python.Python.3.12 GitHub.cli`
2. Log in: `gh auth login` (choose GitHub.com and log in with a browser). The token needs the `repo` scope to read private repositories, and `read:org` to list an organization's repositories: `gh auth refresh -s repo,read:org`.
3. Check access: `gh repo list <org> --limit 5`. If it shows nothing or only public repositories:
   - with more than one account, switch to the one with access: `gh auth switch --user <login>`;
   - the organization may restrict third-party applications or use single sign-on: an organization owner needs to approve the GitHub CLI, or you authorize it for the organization at https://github.com/settings/applications.

The clones live in `~/.cache/team-productivity/repos/` (or `$XDG_CACHE_HOME`). Delete the folder to free the space; the next run clones again.

## Linear: the Linear MCP server

The skill calls the Linear tools `list_teams` and `list_issues`. Set up the official Linear MCP server in one of two ways:

- **Plugin (simplest):** in Claude Code, run `/plugin install linear@claude-plugins-official`.
- **Directly:** in a terminal, run `claude mcp add --scope user --transport http linear https://mcp.linear.app/mcp`.

Then authenticate: in Claude Code run `/mcp`, choose `linear` and follow the browser login. Start a new conversation (or restart Claude Code) so the tools load. Check it worked by asking Claude to list your Linear teams.

In the Claude desktop app or claude.ai, Linear can be added as a connector (Settings, Connectors), but the GitHub part still needs Claude Code.

## Linear: a read-only API key (faster, optional)

The MCP server returns at most 250 issues per call, and Claude has to copy each page into a file for the script to count. That is fine for a few hundred issues. A team that creates dozens of issues a day goes past that in a 60-day window, and then the API key is much faster: the script reads the issues directly and nothing passes through the conversation.

1. In Linear, open Settings, then Security & access, then Personal API keys (in older versions, Settings, then API), and create a key with **read** access only. You can also limit it to the teams you want to measure.
2. Put it in your shell profile (`~/.bashrc`, `~/.zshrc` or similar), never in the conversation:
   ```bash
   export LINEAR_API_KEY="lin_api_..."
   ```
3. Open a new terminal and start Claude Code again, so it sees the variable. Check with `python3 <skill-dir>/scripts/linear_activity.py --list-teams`.

## Troubleshooting

| Problem | What to do |
|---|---|
| `gh: command not found` | Install the GitHub CLI (step 1). |
| `gh repo list` returns nothing | Wrong account or the organization blocks the CLI (step 3). |
| `clone failed` warnings | The account cannot read that repository; the rest of the report still runs. Say in the report which repositories were skipped. |
| The pull request search is skipped with a rate-limit message | Wait a few minutes and rerun with `--skip-sync`, or use `--no-prs`. |
| No Linear tools | The Linear MCP server is not set up or not authenticated (see above). |
| Linear returns an authentication error | Run `/mcp`, choose `linear`, and authenticate again. |
| `LINEAR_API_KEY is not set` | The variable is not in the environment Claude Code started from (see the API key steps). |
| `Linear API error: Authentication required` | The key is wrong or was revoked; create a new one. |
