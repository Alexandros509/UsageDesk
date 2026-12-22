# Security and privacy

UsageDesk starts official CLIs and launches user-selected local files.

## Data handling

- UsageDesk does not sign in to any AI service and does not read or store passwords,
  tokens or cookies.
- Claude: connecting changes `statusLine` in the Claude Code `settings.json` to a
  script in UsageDesk's data folder. The script stores only the 5-hour and 7-day
  percentages, reset times and the time received, then runs the status line that was
  configured before. Disconnecting restores the original setting. A status line that
  was changed after connecting is left alone.
- Codex and Antigravity: the installed official CLI is started for each query and
  handles sign-in and its own network traffic. Its credential files are not read.
- Only the link status and CLI paths are stored, with current-user Windows DPAPI and
  restricted local ACLs.
- The first start of beta.12 deletes Claude, Codex, Grok and Grok Bot connection data
  stored by earlier versions. This does not revoke sessions on the service side.
- No UsageDesk telemetry or collection server. The app itself sends requests only for
  update checks and the optional Codex reset watch, over HTTPS.
- HTTP redirects and automatic proxy environment configuration are disabled.
- Disconnecting does not sign out of Claude Code or a CLI.

## Reporting a problem

For UI bugs, include the app version, Windows version, steps and a redacted image.
Never attach tokens, `auth.json`, DPAPI files, user
configuration backups or unredacted network dumps.

For credential-exposure issues, use GitHub private vulnerability reporting when
available. If unavailable, request a private contact route without posting exploit
details or secrets in a public issue.

## Publication boundaries

The repository excludes runtime credentials, user settings, local reference clones,
test output, Python environments, logs, dumps, binaries and private working notes.
Test data is synthetic.

Only register files you intend to open or execute. File associations may execute
code, and a child application can continue running after UsageDesk exits.
