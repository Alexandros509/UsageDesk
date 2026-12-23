# Security and privacy

UsageDesk starts official CLIs and launches user-selected local files.

## Data handling

- UsageDesk does not sign in to any AI service and does not read or store passwords,
  tokens or cookies.
- Claude, Codex, Antigravity and Grok: the installed official program is started for
  each query and handles sign-in and its own network traffic. Its credential files are
  not read.
- The Claude query runs `claude -p /usage` without tools, MCP servers or a saved
  session. API keys and tokens in environment variables are not passed to it.
- If beta.12 changed `statusLine` in the Claude Code `settings.json`, the original
  setting is restored. A status line that was changed afterwards is left alone.
- Only the link status and CLI paths are stored, with current-user Windows DPAPI and
  restricted local ACLs.
- The first start of beta.12 or later deletes sign-in data stored by beta.11 and
  earlier, including Grok Bot. This does not revoke sessions on the service side.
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
