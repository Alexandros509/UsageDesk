[한국어](RUNBOOK.md) | [**English**](RUNBOOK.en.md)

# UsageDesk release runbook

Prepare, verify and publish a Windows x64 installer and portable release, then recover if an update fails.
Run commands in PowerShell at the repository root. Adding or pushing this document does not publish a GitHub Release.

## 1. Freeze the release source

- After a34, follow [SemVer 2.0](https://semver.org/). Use `0.2.0-beta.11` for the app, pyproject and ZIP, `v0.2.0-beta.11` for the GitHub tag and Python-normalized `0.2.0b11` in uv.lock.
- Increment each prerelease counter through `alpha.N`, `beta.N` and `rc.N`. Drop the suffix for stable releases. During initial development, increment minor for new features and patch for compatible fixes. Document compatibility changes in CHANGELOG.md.
- Prepare the development environment with `setup.ps1` on Windows 11 x64. Skip this if it is already installed.
- For application changes, align the version in `pyproject.toml`, `uv.lock`, `src/usagedesk/__init__.py` and both READMEs. Do not replace an already published version's ZIP with different contents.
- Update Korean and English documentation, examples and limitations. Generate screenshots with `scripts/render_readme.py --language ko` and `--language en`, using synthetic data instead of real accounts.
- If dependencies changed, review `packaging/sources.json`, the runtime inventory and third-party notices. See [DISTRIBUTION.md](DISTRIBUTION.md) (Korean) for the distribution requirements maintained by this project.
- Complete the publication review below, commit using Conventional Commits, push, and identify the exact release commit.

```powershell
git status --short
git log -1 --oneline
$releaseCommit = git rev-parse HEAD
$releaseVersion = & .\.venv\Scripts\python.exe -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read release version' }
$releaseDir = Join-Path 'dist' $releaseVersion
```

Do not proceed with a dirty working tree or a target commit that has not been pushed.

## 2. Review public files and privacy

```powershell
git ls-files
git check-ignore -- language.json hotkeys.json display.ini config.json secrets/claude.dpapi .test-data/example.json
```

- Inspect tracked files and commit diffs for tokens, passwords, callback URLs, real account identifiers, personal paths/email addresses and real usage screenshots. These commands alone are not a content audit.
- `.gitignore` does not remove already tracked files. Remove accidentally tracked private files from the index before publication. Revoke and replace credentials that were already exposed; follow [SECURITY.md](SECURITY.md).
- `public_files()` in `scripts/package_release.py` is the source ZIP allowlist. Do not add authentication files, local settings, logs, `.test-data` or live user directories.
- `%LOCALAPPDATA%\UsageDesk` and `%USERPROFILE%\.grok` are not distribution inputs. Keep private settings backups out of public archives too.

## 3. Run automated checks and build

```powershell
.\scripts\test.ps1
if (-not $?) { throw 'Tests or lint failed' }
.\build.ps1
if (-not $?) { throw 'Build or packaged smoke test failed' }
git status --short
```

`test.ps1` runs pytest and Ruff. `build.ps1` verifies dependency source hashes, prepares notices, builds the required Qt components into the EXE bundle, and checks startup/shutdown with isolated settings.
If the build modifies tracked files, review and commit those changes, update the target commit, and rebuild. Do not package a failed build.

## 4. Verify EXE behavior

In beta.3, enable the full bar, focus capsule, single tray icon, floating button and taskbar in **Display and launcher**. Close Settings to the tray and verify that the floating button stays visible. Check capsule-only folding, capsule cycling and restart persistence, popup contrast and resets, and service window icons/minimize/disposal on mode changes. Double rings pair inner 5h and outer weekly quotas only within the same account/shared pool. Missing periods must not become 0%, and independent pools must never be combined. `scripts/render_compact.py --output <dedicated-output-folder>` renders Qt surfaces with synthetic quotas. Offscreen window tests do not establish actual Explorer button placement.

Toggle service names off/on and verify width reduction/restoration. Icons, hover details, accessible names and gauges must remain available. Enabled CPU readings must fit below each icon without overlap. Check Compact/Standard/Prominent sizes, restart, tray restoration and unchanged program names. In Custom mode, uncheck all Grok quotas and enable entire-service hiding: Grok's name, icon and CPU area must disappear while separately selected Grok Bot remains visible. Antigravity captions must show only periods such as 5h/7d regardless of the name setting. Verify that hover details and Usage details still identify each model group.

Antigravity reads groups/buckets from the official `agy -p /usage --output-format json` command. Verify Gemini/Argon/Neon/Claude-GPT groups, shared-bucket deduplication, missing values as `—`, same-group weekly exhaustion, separation from other services/pools, link restoration/disconnection, missing CLI, malformed/oversized output, timeout and cancellation. Leave interactive sign-in to the user; synthetic CLI tests do not establish live account success. Install the CLI separately. Do not distribute tokens or directly call Google's internal APIs.

For Grok Bot, verify local Cursor/manual web-session connection, encrypted persistence, restart restoration and disconnect. It must take no bar space before connection. With dummy credentials, test 38% used/62% remaining, reset/hover/visibility, four-service overflow, stopping after 401 and honoring 429 wait periods. Do not report live account validation until values have been compared with the actual account.

Use a unique test directory that cannot change real user settings.

```powershell
$smokeData = Join-Path (Get-Location) ('.test-data\release-' + [guid]::NewGuid().ToString('N'))
$releaseExe = Join-Path $releaseDir 'UsageDesk\UsageDesk.exe'
& $releaseExe --data-dir $smokeData --window
```

- Confirm that the gear button and `⋯ → Settings` open the same management window.
- Check Korean/English switching and restart, Light/Dark window themes, and readable menus and dropdowns.
- Switch bar widths back and forth; confirm top/bottom/floating placement survives tray mode and restart.
- Right-click the bar or use `⋯ → Move to monitor` to move both ways while keeping top/bottom docking. The previous display's work area must be restored, and the bar must not overlap maximized windows on the destination. Include displays with different scaling, such as 100% and 150%.
- Check Last used/Always use primary/Selected monitor preferences, restart, tray restoration and primary-display changes. Disconnecting the target must fall back to the primary display. With return-on-reconnect enabled, reconnecting restores the target; with it disabled, the bar stays on the fallback. Schedule physical power/cable tests separately when they will not interrupt the user's work.
- Check quota selection, hiding entire services, used/remaining percentages, reset times and hover details, long program names and the `+N` menu.
- Register and open sample files; check hotkey assignment, conflicts and clearing. Do not use files containing personal information.
- Switch Type between File/Web link in the Add/Edit dialog and verify input preservation and saving. Confirm a local test URL opens from the bar/tray in the default browser and that links have no working-directory or console controls. Open settings containing web links with version 0.1.0a20 or later.
- If live account verification is needed, use a separately authorized account. Confirm missing values are not treated as 0% usage, previous data is labeled, and a valid response restores normal display. Keep test credentials out of distribution files.
- With dummy Grok credentials, verify proactive refresh, one retry after 401, shared locking, revoked refresh tokens, network/write failures and disconnect during rotation. Also check recovery after CLI sign-in and that disconnected accounts remain disconnected.
- For period-only Grok responses, check `—`, reset time and connected authentication. Preserve old values only within the same period, and check Save button contrast in light/dark themes.
- Exit fully with `⋯ → Exit`, then verify restart and second-instance handoff. The window's X button is not a full exit.

## 5. Generate corresponding sources and checksums

```powershell
& .\.venv\Scripts\python.exe scripts/package_release.py
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed' }
& .\scripts\test_updater.ps1
& .\scripts\sign_update.ps1
Get-Content (Join-Path $releaseDir 'SHA256SUMS.txt')
Get-FileHash -Algorithm SHA256 -LiteralPath `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-windows-x64.zip"), `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-sources.zip")
```

Compare the calculated hashes with `SHA256SUMS.txt` and extract both ZIPs to separate directories for inspection.

- EXE ZIP: include the executable, `_internal`, `licenses`, distribution notices and `BUNDLE-INVENTORY.json`.
- Source ZIP: include matching application sources, build scripts, bilingual documentation and corresponding dependency archives under `third-party-sources`.
- Run the extracted EXE with clean test settings. Stop publication for archive failures, missing notices/sources or included private data.

## 6. Publish the Windows installer and portable ZIP together

Run this command from the Windows signing account after pushing the reviewed version to main.
It repeats the checks and builds in sections 3–5. Use PowerShell 7, authenticated GitHub CLI and NSIS 3.13.
Save reviewed bilingual release notes at the path below. Include changes, installation, update instructions and any signing limitations.

~~~powershell
.\.venv\Scripts\python.exe scripts/publish_release.py --publish --notes-file .release-cache\release-notes.md
~~~

The script checks the clean commit and new tag, tests the app and updater, builds both packages and signs the update metadata locally.
It compares the eight draft assets against local SHA-256 digests before publishing and verifies GitHub Latest afterward.
The assets are Setup.exe, its .sha256, both ZIPs, SHA256SUMS.txt, update.json, update.json.sig and channels.json. The publisher combines published releases and the new version to select stable and prerelease-inclusive channels. The stable slot is null until the first stable release. The packaged helper verifies the signed index before upload.
Beta tags retain their SemVer suffix and use GitHub Latest with Pre-release off. Stable-only clients still skip beta tags.
If an upload fails, inspect the draft before retrying. Existing tags and releases are never overwritten.
Omit both arguments to verify local files only. Use --makensis to specify a compiler outside PATH or the local NSIS cache.

## 7. Replace an installation and roll back

1. Exit through `⋯ → Exit`. Stop replacement if executable files are still locked.
2. Back up the existing application folder under a dated/versioned name. Before moving or deleting files, verify resolved absolute paths remain inside the intended installation location.
3. Install the **entire UsageDesk folder** from the new ZIP. Do not replace only the EXE or mix `_internal` files from different versions.
4. Preserve `%LOCALAPPDATA%\UsageDesk` and the Grok CLI authentication directory. Verify language, placement, hotkeys and connection state.
5. If the update fails, exit the new app and restore the previous application folder. If the old version cannot read a newer settings format, keep private settings intact and investigate with an isolated `--data-dir`.
   Version 0.1.0a24 adds monitor preference fields to existing display settings. Older versions ignore them. If needed, select **Always use primary monitor** in the new version before rolling back. Authentication, program and hotkey storage formats are unchanged.
   Version 0.1.0a30 adds display mode, resume mode and focused-service settings. Recover by selecting **Classic full bar** or restoring the bar from the tray. Select the classic bar before rolling back to retain the original placement. No authentication migration or irreversible data changes are involved.
6. Record the version, commit, verification results, hashes and known issues in the Release record. Do not include credentials or personal paths.


## In-app update signing

Build with the Windows .NET Framework 4.8 C# compiler. Sign the final archive metadata after packaging on the release account with the non-exportable CNG key `UsageDesk.Release.P256.v1`. Publish update.json and update.json.sig alongside the two archives and checksums. Never sign a modified archive under an existing version. Run the updater integration tests with a disposable key. A lost signing key requires a manual trust bootstrap. Ship a key migration while the old key is available. Authenticode is separate.
