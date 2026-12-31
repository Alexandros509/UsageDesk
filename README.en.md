[한국어](README.md) | [**English**](README.en.md)

<div align="center">

<img src="src/usagedesk/assets/usagedesk-icon.png" width="88" alt="UsageDesk icon" />

# UsageDesk

**AI usage limits and your favorite programs and files, in one Windows toolbar.**<br/>
**4 AI Services Unified · Pace Graph & Alerts · Program & Web Launcher**

*An independent Windows desktop utility that tracks quotas and reset timers for Claude, Codex, Antigravity, and Grok with shape-coded gauges and pace graphs — while launching your favorite apps, documents, and web links from the same bar.*

<p>
  <img src="https://img.shields.io/badge/Version-0.2.0--beta.22-0969da?style=flat-square" alt="Version" />
  <img src="https://img.shields.io/badge/License-MIT-16a34a?style=flat-square" alt="License" />
  <img src="https://img.shields.io/badge/Platform-Windows%2011%20x64-0078d4?style=flat-square" alt="Windows 11 x64" />
  <img src="https://img.shields.io/badge/Tests-pytest%20640%20passed-16a34a?style=flat-square" alt="Tests" />
  <img src="https://img.shields.io/badge/Lint-Ruff%200%20errors-059669?style=flat-square" alt="Lint" />
  <img src="https://img.shields.io/badge/UI-Korean%20%2F%20English-6366f1?style=flat-square" alt="i18n" />
</p>
<p>
  <img src="https://img.shields.io/badge/Python-3.13-3776ab?style=flat-square" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/PySide6-Qt%206-41cd52?style=flat-square" alt="PySide6" />
  <img src="https://img.shields.io/badge/HTTP-httpx-0ea5e9?style=flat-square" alt="httpx" />
  <img src="https://img.shields.io/badge/Security-Windows%20DPAPI-7c3aed?style=flat-square" alt="Windows DPAPI" />
  <img src="https://img.shields.io/badge/Docking-Windows%20AppBar-0f172a?style=flat-square" alt="Windows AppBar" />
  <img src="https://img.shields.io/badge/Package-uv%20%2F%20PyInstaller-d97706?style=flat-square" alt="uv and PyInstaller" />
</p>

<p>
  <a href="#-getting-started--provider-matrix--portable-build">
    <img src="https://img.shields.io/badge/⚡_Quick_Start_(Source)-setup.ps1_·_run.cmd-0078d4?style=for-the-badge" alt="Quick Start" />
  </a>
  <a href="#-getting-started--provider-matrix--portable-build">
    <img src="https://img.shields.io/badge/📦_Portable_EXE_Build-build.ps1_(x64)-0f172a?style=for-the-badge" alt="Portable EXE Build" />
  </a>
  <a href="DISTRIBUTION.md">
    <img src="https://img.shields.io/badge/🛡️_Distribution_%26_Licenses-SHA256_·_MIT-374151?style=for-the-badge" alt="Distribution and Licenses" />
  </a>
</p>

<sub>Windows 11 x64 · Installer EXE · Portable ZIP · Python 3.13 + uv &nbsp;·&nbsp; <a href="#-privacy-local-storage--security-policy">No Stored Sign-ins · Zero Telemetry</a></sub>

**[Download the beta.22 installer](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-Setup.exe)** · [Installer SHA-256](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-Setup.exe.sha256) · [Portable ZIP](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-windows-x64.zip)

<p>
  <a href="#-background-comparison--fit-check">Background &amp; Fit</a> ·
  <a href="#-feature-showcase">Features</a> ·
  <a href="#️-architecture--powered-by">Architecture</a> ·
  <a href="#-resilience--account-connection-flow">Resilience &amp; Auth</a> ·
  <a href="#-getting-started--provider-matrix--portable-build">Start &amp; Build</a> ·
  <a href="#️-hotkeys-bar-controls--local-files">Controls &amp; Files</a> ·
  <a href="#-verification--key-engineering-decisions">Verification</a> ·
  <a href="#-frequently-asked-questions-faq">FAQ</a> ·
  <a href="#-privacy-local-storage--security-policy">Security</a> ·
  <a href="#-documentation-index">Docs</a> ·
  <a href="#️-license--acknowledgments">License</a>
</p>

</div>

> [!IMPORTANT]
> **Independent Open-Source Windows Utility · Direct Local Requests**<br/>
> Inspired by [Usage4Claude](https://github.com/f-is-h/Usage4Claude) (MIT), UsageDesk is an independent Windows application written in Python/Qt. It is not an official Windows port and is not affiliated with Anthropic, OpenAI, Google, or xAI. It reads only the values that each service's official program provides on your PC, and never reads or stores sign-in tokens or cookies. There are no analytics or collection servers.

<div align="center">

![UsageDesk toolbar in dark mode](docs/images/toolbar-dark-en.png)

![UsageDesk toolbar in icon-only mode](docs/images/toolbar-icons-en.png)

<sub>Screenshots are rendered from real widgets in an isolated directory using <strong>synthetic example data</strong>. No real account usage, personal paths, or credentials are included. Percentages show remaining quota.</sub>

</div>

---

[Changelog](CHANGELOG.md) · [Latest public prerelease 0.2.0-beta.22](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.2.0-beta.22) · [a34](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a34)

### beta.22 Account placement and analytics

- In **Manage accounts → Placement · primary accounts**, select accounts for the bar, capsule, tray, floating button and taskbar. Service filters still apply. Select a primary manually or by highest balance, highest weekly balance or latest observed increase. Adjust cooldown and minimum gap.
- **Analytics** compares the current cycle, 7 days and 30 days. The solid line tracks remaining quota. The dashed forecast applies the selected rate and 0.5–2× multiplier. Interval rows show unscaled estimates. The overview and optional depletion alerts use the past hour.
- The dashboard shows peak weekdays and hours and suggests a healthier account from recent readings of the same service. Personal estimates require three historical samples for the same local hour. Walk-forward mean absolute error compares predictions with subsequent observations. Missing data leaves gaps.
- Unencrypted local **usage-history.sqlite3** stores time, limits, percentages and a hashed identity when available. Active history is pruned to 35 days on collection. Disconnect to delete or archive. Archives remain until manually deleted in Analytics. Use separate profiles where the CLI cannot identify account changes.

![UsageDesk Analytics](docs/images/analytics-en.png)

### beta.17 Multiple accounts

- Open **Manage accounts** in Usage & accounts. Add a separate profile, sign in through the official CLI, then view remaining quota, rename, reorder, pause or choose a primary account.
- Gemini and Grok profiles are experimental. Concurrent live sign-in renewal has not been verified. The CLI may store credentials in private profile files. Disconnecting keeps those folders.
- Matching Codex identities stop duplicate polling when available. Avoid linking the same account twice on other services.

![UsageDesk](docs/images/profiles-en.png)

### Gemini background sign-in fix in beta.16

- Gemini checks now use `agy usage --json`. When sign-in is required, polling stops. Open the Antigravity connection dialog in **Usage & accounts**, sign in and reconnect.
- Duplicate wake events trigger one refresh after 10 seconds. If the network check fails, UsageDesk skips the CLI and labels the last reading as previous data.
- If your CLI lacks `agy usage`, UsageDesk prompts you to update it. Existing account links and saved CLI paths are preserved.

### Icon alignment and launch at login in beta.15

- The taskbar, tray, focus capsule and expanded floating button now center service logos on the rings. The Gemini star is larger, the Codex tile is slightly smaller, and the full bar centers its logos more precisely.
- **Startup options** now appears first in General settings. **Launch UsageDesk at Windows sign-in** takes effect immediately. Your existing choice is preserved.

### First connection and Codex discovery in beta.14

- In **Usage & accounts**, select an unlinked service name or **Connect** to open its connection dialog. Select a linked service to see detailed limits.
- UsageDesk checks PATH, common install locations and the CLI bundled with the registered Windows Codex app. If a Store update moves the bundled CLI, UsageDesk looks for the new path on the next refresh.
- If the executable is missing, open the installation guide and use **Search again** in the same window. Once found, choose **Connect current CLI account**. Use **Open Codex CLI sign-in** first if needed.

![First connection](docs/images/connect-start-en.png)

| CLI not found | CLI detected |
|---|---|
| ![Installation and retry](docs/images/codex-missing-en.png) | ![Connect current account](docs/images/codex-connect-en.png) |

### beta.13 Claude fix and Grok

- **Claude**: the status line link in beta.12 received values only from Claude Code in a terminal, so nothing appeared if you used only the desktop app. UsageDesk now reads `/usage` from the official Claude Code on the refresh schedule. It finds both the terminal version and the one inside the desktop app, and the query does not call a model. Per-model limits are back.
- **Status line restored**: if you connected Claude in beta.12, the first start restores your original status line setting and switches to the new method. You do not need to reconnect.
- **Grok**: the account limit comes from the installed official Grok CLI. The CLI handles sign-in and token renewal, and UsageDesk does not read its tokens. Reconnect it in the Usage tab.
- **What may change**: the official docs mark the Claude `usage_report` format as experimental, and the xAI user guide does not list the Grok query. A program update may stop either one. UsageDesk then shows an error instead of estimating numbers.
- **Cursor** still opens its official page. The earlier Grok Bot query used a Cursor web session token, so it stays removed.

### Update checks in beta.11

- Installed and portable builds read a signed `channels.json` from GitHub Latest without signing in or consuming the unauthenticated REST API quota.
- Disable **Include prereleases** to receive only stable releases. Enable it to select the newest stable or prerelease version. A beta marked Latest on GitHub remains a prerelease in the app.
- Verified results are cached in memory for five minutes. Switching channels reuses the index and repeats the selection. Rate limits pause requests until the displayed local retry time, with a one-minute fallback if the server gives no time.
- Network, HTTP and signature failures have distinct messages. An unverified index cannot trigger an update. The download and installer still verify the signed ZIP metadata and digest.

If beta.10 or earlier hits the old rate limit, use the installer or ZIP above. Developer runs from source still use the REST API.

<details><summary>Example retry message</summary>

![Example rate limit notice](docs/images/update-limit-en.png)

</details>

### Themes and live previews in beta.10

- Select **System**, **Light** or **Dark** at the bottom of the sidebar. UsageDesk applies and saves the choice immediately.
- The combined preview, all five individual modes, floating details, taskbar thumbnails and tooltips follow the selected theme.
- An explicit bar theme takes precedence in previews. Choose **Follow app theme** in the full bar settings to match the app.
- The sidebar no longer has a **Show usage bar** button. Use the tray context menu or the bar toggle shortcut to restore it.

| Light | Dark |
|---|---|
| ![Light service layout](docs/images/service-layout-en.png) | ![Dark service layout](docs/images/service-layout-dark-en.png) |

### Settings in beta.9

- **Usage & Accounts** compares 5-hour and weekly limits, reset countdowns and connection status for Claude, Codex, Gemini and Grok. Select a service for account controls and detailed limits. A dash means no value is available.
- Select a mode count to open the service matrix. Enable all five modes together or choose a subset and a default. Preview the combined layout inline or open a mode for a focused preview.
- Colored buttons in diagnostics open the matching settings. Graph settings and the preview align side by side in wide windows.
- **Shortcuts** keeps existing programs, files, folders and web links together.

![Usage and account details](docs/images/accounts-en.png)

![Graph and time settings](docs/images/graph-settings-en.png)

### Weekly rings in beta.8

Fixed a visible bump at the right edge of the taskbar ring as weekly usage passed 25%. Progress now changes color along a fixed outline. The fix also covers the tray, focus capsule, floating button and circular gauges on the full bar.

[Compare 24–28% and the different display modes (Korean labels)](docs/images/ring-comparison.png)

### Display and settings in beta.7

- Choose services and 5h or 7d periods per mode in the layout table. Preview the expanded tray list or just the selected taskbar style. Sample data appears before you connect.
- Restore default limits from the bar when a selection is empty. Missing usage, retry and reconnect states are distinct. Codex credits no longer stand in for quota percentages.
- Keep multiple sections open while searching. The settings window remembers expanded sections and scroll positions. Right-click to expand or collapse all.

![Expanded tray preview](docs/images/tray-settings-en.png)

### Quota alignment in beta.6

Percentages and reset times now align to separate right edges in taskbar hover cards and thumbnails. Reset times end 14px from the right edge. The tray and service details use a divider between 5h and 7d, with each percentage aligned above its countdown. Window widths are unchanged.

| Taskbar hover | Windows thumbnail | Tray popup |
| --- | --- | --- |
| ![Taskbar hover](docs/images/strip-hover-en.png) | ![Taskbar preview](docs/images/button-preview-en.png) | ![Quota columns](docs/images/quota-popup-en.png) |

### Windows installation and in-app updates

Run Setup for a per-user installation without administrator privileges. Choose the destination and optional desktop shortcut. The default executable is `%LOCALAPPDATA%\Programs\UsageDesk\app\UsageDesk.exe`. Launch from Start and uninstall via **Settings → Apps → Installed apps**. Uninstalling preserves user settings.

When switching from portable, quit the existing app from the tray and install into a separate directory. Both builds use the same default settings. Replace any old taskbar pin with the new Start menu entry. Both builds support in-app updates without rerunning Setup.

**From beta.5 through beta.17**, enable **Include prereleases** in General settings, then choose **Check for updates → Download and verify → Update and restart**. If automatic downloads are enabled, confirm the restart after verification.

**Install this release manually once if you use beta.4 or earlier.** Exit from the tray, back up the installation folder, then extract the complete Windows x64 `UsageDesk` folder to the same path and run `UsageDesk.exe` to preserve your pin.

- Use **General → Check for updates** to read future release notes and download the update. Cancel during download or defer installation after verification. Installation requires your confirmation to restart.
- Startup checks, 24-hour checks and prereleases are enabled by default. Automatic downloads are off. Disable both check options to prevent automatic checks.
- The updater checks the ECDSA P-256 signature, ZIP size and SHA-256 digest. It restores the previous app folder if startup fails. The Windows executables have no Authenticode signature.
- Taskbar hover and thumbnail widths now start at 190px and 280px and expand for longer countdowns. The tray popup is 320px wide and the taskbar detail window is 330px.

Use a dedicated writable folder with its own writable parent and keep UsageDeskUpdater.exe beside the app. Updates use Windows .NET Framework 4.8. The previous build is kept in the sibling `.previous` folder. Settings stay under `%LOCALAPPDATA%\UsageDesk` with a snapshot of root JSON and INI files in `updates\previous-settings`. Source runs can open the GitHub release page. If verification fails, the current build stays in place.

![Update progress with sample data](docs/images/update-settings-en.png)

**Local builds** · Pin `dist\current\UsageDesk.exe` once. After six startup checks, `build.ps1` refreshes that copy and retains the previous copy under dist. If it is running, exit it and run `.\.venv\Scripts\python.exe scripts/promote_build.py`. Service buttons exist while the app runs.

[Verification matrix (Korean)](docs/verification-beta2.md) · **Display and launcher → Taskbar** · Enable it independently or choose taskbar-only mode. Windows buttons use native ordering and thumbnail previews. **Dock beside tray** shows a separate strip on the primary display. Adjust icon size, spacing, tray gap, automatic hiding and full-screen behavior. The strip estimates available space and moves above the taskbar when crowded. Explorer versions and third-party taskbars may report different bounds. Hover to see quotas and click for details.

Since **beta.2**, UsageDesk keeps the strip visible when you minimize Settings. If Explorer covers the strip, UsageDesk restores it without activating the window. To free up room, open [Windows taskbar settings](https://support.microsoft.com/windows/experience/personalization/customize-the-taskbar-in-windows), set taskbar alignment to **Left**, and choose **Search icon only** or **Hide**. In UsageDesk you can also reduce icon spacing and allow shrinking before the strip moves above the taskbar. Windows does not reserve space for this strip.

**Multiple displays** · Open **Display and launcher → Full bar** or another display page. Under **Show together**, check any combination of the five modes and click **Save**. The counter shows how many are enabled. The left menu selects a settings page. **Default display** keeps the other modes active. **Services** previews the group. Clearing all five leaves the app menu in the system tray.

Drag each floating window to save its own position. Fold the capsule separately with its down arrow. Windows controls the tray and native taskbar button order. The companion strip remembers its spacing relative to the primary tray.

**Settings** · Explore 14 pages in three sections. Search by field or option, review changes before saving, and expand a section to edit it. The Services tab maps three directions to services, with separate floating and taskbar selections. Preview expansion at nine screen positions and simulate crowded, hidden or full-screen taskbars. In narrow windows, the full bar preview wraps into rows and scroll vertically when needed. Changes to the preview do not move the active bar.

## 📌 Background, Comparison & Fit Check

Working across Claude, Codex, Antigravity, and Grok means constantly opening separate browser tabs just to check when five-hour or weekly quotas run out and reset. **UsageDesk** eliminates that context switching and keeps everything visible in one compact Windows bar.

- **Compare quotas and resets** for Claude, Codex, Gemini and Grok on the bar.
- **Instant visual clarity**: Shape-coded gauges (5h circle, 7d dashed circle, model rounded square, Extra Usage chamfered square with currency spend, Codex credits hexagon), 3-tier usage-based severity colors, 1-click spring-animated used/remaining toggle, and a weekly Pace Graph.
- **Built-in refresh resilience**: Adaptive Smart Refresh (`1m → 3m → 5m → 10m`), post-reset verification polls (`+1s / +10s / +30s`), Windows sleep-wake recovery refresh, and exponential backoff.
- **Quota bar + desktop launcher in one**: Pin EXE/BAT/Python scripts, HTML pages, PDFs, folders, documents, and web links next to your gauges, with floating / top- or bottom-docked AppBar / tray-only placement and multi-monitor restore.
- **Floating button** is under Display and launcher. Assign the three positions and choose taskbar services independently. Hover the center for all services or an arc for one. Click to expand and press Esc to close. At screen center, the icons fan upward at 60° intervals. To show only the taskbar, leave just Taskbar checked under Show together. Hover a docked icon for quotas and reset times, then move away to dismiss the card. Gemini uses the Gemini pool in Antigravity.
- **Space-saving display modes**: Choose Single tray icon, Focus capsule, or Taskbar button per service under **Display and launcher → Services → Show together**. Double rings show inner 5h and outer segmented weekly quotas; unavailable periods remain `—`. The focus capsule shows 5h and 7d percentages with reset countdowns. The right arrow cycles services. The down arrow hides only the capsule. Click the tray icon or choose **Show focus capsule again** from its menu to restore it. Windows button mode creates one window button with a live ring icon per service; clicking opens its details. Windows controls button spacing, and these runtime windows cannot be pinned separately. Program shortcuts and CPU sections remain available in the classic full bar.

### How does UsageDesk compare?

| Area | Manual Browser Dashboards | Single-Provider CLIs | macOS Menu Bar Monitors | **UsageDesk** |
| --- | --- | --- | --- | --- |
| **Multi-provider coverage** | Separate tab per service | 1 service at a time | 1–2 services | **4 AI services in one view** |
| **Always-on desktop visibility** | Requires switching windows | Requires terminal input | macOS only | **Windows AppBar dock / floating bar / tray-only** |
| **Burn-rate & proactive alerts** | Raw numbers only | Manual check | Partial | **Weekly Pace Graph (incl. weekdays-only) + Windows threshold/reset alerts** |
| **Daily launcher & workflow** | None | None | None | **Apps, scripts, files & web links + global hotkeys + optional local CPU** |
| **Privacy & troubleshooting** | Browser sessions | Local files | Keychain | **No stored sign-ins + auto-redacted Markdown diagnostics** |

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>✅ Great fit if you...</h4>
      <ul>
        <li>Use <strong>two or more</strong> of Claude, Codex, Antigravity, or Grok and plan work around reset windows</li>
        <li>Want <strong>used/remaining, Extra Usage spend, Codex credits, and burn pace</strong> visible without leaving your IDE</li>
        <li>Want <strong>Windows tray alerts</strong> before hitting limits plus quick-launch shortcuts on the same bar</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h4>➖ Consider another tool if you...</h4>
      <ul>
        <li>Need a native macOS menu-bar utility → <em><a href="https://github.com/f-is-h/Usage4Claude">Usage4Claude</a></em></li>
        <li>Track metered API token invoices or enterprise org billing → <em>Provider billing consoles</em></li>
        <li>Require a code-signed enterprise MSI or proxy management UI → <em>Current scope is personal beta builds</em></li>
      </ul>
    </td>
  </tr>
</table>

| Area | Delivered Scope | Status |
| --- | --- | --- |
| **Multi-provider Bar & Launcher** | Claude · Codex · Antigravity · Grok · Multi-monitor AppBar · Files/Folders/Web links · Hotkeys · CPU | ✅ Done |
| **Resilience, Alerts & Pace Graph** | Smart Refresh · Reset verification · Wake refresh · Windows threshold/reset alerts · Weekdays-only Pace Graph | ✅ Done |
| **Sidebar Settings UI & Diagnostics** | Left-rail navigation + card Light/Dark UI · KO/EN UI · Launch at login · Update check · Auto-redacted Diagnostics | ✅ Done |

---

## ✨ Feature Showcase

<table>
  <tbody>
    <tr>
      <td width="42%" valign="top">
        <h3>1. Shape &amp; 4-Split Gauges, Custom Ring Colors &amp; Concise Captions</h3>
        <p>Distinguish every limit at a glance: <strong>5h solid circle</strong>, <strong>7d 4-split circle</strong> (choose <code>+</code> cross split, <code>×</code> diagonal split, or solid circle), <strong>model squares</strong>, <strong>Extra Usage</strong> (with dollar spend), and <strong>Codex credits hexagon</strong> (<code>250</code>, <code>2.5k</code>, <code>∞</code>). Captions put remaining time on the left and window on the right, e.g. <code>6d 21hr │ 7d</code>.</p>
        <p>Customize <strong>ring icon colors</strong> by usage severity, provider brand, limit type, monochrome, or <strong>per-element color pickers (5h / Weekly / Model / Extra)</strong>, and middle-click any gauge for a spring-animated used/remaining toggle.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/toolbar-dark-en.png" alt="UsageDesk toolbar in dark mode" />
        <br/><br/>
        <img src="docs/images/toolbar-light-en.png" alt="UsageDesk toolbar in light mode" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>2. Weekly Pace Graph &amp; Quick Switch</h3>
        <p>Toggle between standard progress bars and the <strong>Pace Graph</strong> (usage vs. elapsed cycle time with ideal-pace diagonal and collision-avoiding labels) in one click from the <strong>Usage</strong> tab.</p>
        <p>Enable <strong>Weekdays only</strong> to exclude weekends from weekly burn-rate calculations.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/pace-graph-en.png" alt="Usage tab showing Pace Graph and Extra Usage" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>3. Smart Refresh, Windows Alerts &amp; Time Formatting</h3>
        <p>Choose <strong>Smart adaptive refresh</strong> (1 min active → 3/5/10 min idle) or a fixed cadence in <strong>Data &amp; Alerts</strong>. Reset times trigger <code>+1s / +10s / +30s</code> verification polls, and waking Windows from sleep triggers a delayed refresh.</p>
        <p>Configure 5-hour (1-tier), weekly (2-tier), and extra-usage/credits (2-tier) threshold alerts (<code>50–100%</code>), reset-complete notifications, <code>System / 12h / 24h</code> clock format, and the opt-in <strong>Codex global reset watch (Beta)</strong>.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/data-settings-en.png" alt="Data and Alerts settings tab" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>4. Sidebar Settings UI, Dark Mode &amp; Diagnostics</h3>
        <p>Manage everything in one <strong>left-sidebar + card-based window</strong> with a System/Light/Dark switch and an optional bar theme override, Korean/English switching, <strong>Launch at Windows login</strong>, <strong>GitHub Releases update checks</strong>, and <strong>Reset all settings to defaults</strong>.</p>
        <p>The <strong>Diagnostics</strong> tab runs non-destructive live checks and exports an English Markdown report with tokens, cookies, UUIDs, and Windows user paths automatically redacted.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/settings-dark-en.png" alt="General settings window in dark mode" />
        <br/><br/>
        <img src="docs/images/diagnostics-en.png" alt="Connection Diagnostics tab" />
      </td>
    </tr>
  </tbody>
</table>

<details>
<summary><strong>More Screenshots</strong> — Bar Display Settings · Overflow (+N) · Launcher &amp; Web Links · Hotkeys · Account Dialogs</summary>

<br/>

**Bar Display Settings (Segmented Tabs, Quotas &amp; Monitors)**
<p><img src="docs/images/display-settings-en.png" width="840" alt="Bar display settings" /></p>

<p><img src="docs/images/orbit-settings-en.png" width="840" alt="Service placement" /></p>
<p><img src="docs/images/taskbar-settings-en.png" width="840" alt="Taskbar placement" /></p>

**Compact Single-Row Overflow (`+N` menu)**
<p><img src="docs/images/toolbar-overflow-en.png" alt="Overflow handling in a narrow bar" /></p>

**Shortcuts for programs, files, folders and web links**
<p><img src="docs/images/file-launcher-en.png" width="840" alt="File launcher tab" /></p>
<p><img src="docs/images/web-link-en.png" width="600" alt="Web link dialog" /></p>

**Global Hotkey Settings**
<p><img src="docs/images/hotkey-settings-en.png" width="840" alt="Hotkey settings tab" /></p>

**Claude, Codex, Antigravity &amp; Grok Connection Dialogs**
<p><img src="docs/images/claude-connect-en.png" width="620" alt="Claude Code connection dialog" /></p>
<p><img src="docs/images/codex-connect-en.png" width="620" alt="Codex CLI connection dialog" /></p>
<p><img src="docs/images/antigravity-connect-en.png" width="620" alt="Antigravity connection dialog" /></p>
<p><img src="docs/images/grok-connect-en.png" width="620" alt="Grok CLI connection dialog" /></p>

</details>

---

## 🏗️ Architecture & Powered By

**Beta.1** shares a quota model across live ribbons and previews. The display editor and diagnostics panel load on demand. The launcher stops polling after tracked processes exit. See the [verification notes](docs/verification-beta1.md) for coverage and measurement limits.

**Alpha.5** separates usage rules from desktop I/O. [UsageService](src/usagedesk/usage_service.py) schedules fetches, checks the connection epoch and dispatches notifications through [ports](src/usagedesk/ports.py). The desktop wires provider sessions and storage in [usage_adapters.py](src/usagedesk/usage_adapters.py). You can test these rules without Qt, Windows or a network connection.

Since beta.12, sign-in files from earlier versions are deleted, so reconnect your services when you update from beta.11 or earlier. Other settings are kept. See the alpha.5 [regression checks](docs/verification-alpha5.md).

**Alpha.4** puts shared weekly exhaustion rules in [quota_rules.py](src/usagedesk/quota_rules.py), which imports only the Python standard library. It preserves the original provider values and keeps missing percentages unknown.

[usage_rows.py](src/usagedesk/usage_rows.py) owns the Qt rows. Unchanged cards reuse their widgets while countdowns and pace graphs advance. Full and compact displays share the snapshot comparison.

With six surfaces enabled and synthetic data held steady, the median panel update fell from 3.15 ms to 0.16 ms. See the [measurement scope](docs/verification-alpha4.md).

```mermaid
flowchart TB
    UI["Qt views & workers<br/>usage_ui.py · usage_rows.py"]
    APP["UsageService<br/>usage_service.py"]
    DOMAIN["Domain rules<br/>domain.py · quota_rules.py"]
    PORTS["Ports<br/>ports.py"]
    WIRE["Desktop wiring<br/>usage_adapters.py"]
    ADAPTERS["Sessions · notifications · logs<br/>claude_cli.py · codex_cli.py · antigravity.py · grok_cli.py"]
    STORAGE["CredentialVault<br/>credentials.py"]
    STRIP["Taskbar view<br/>taskstrip.py"]
    UI --> SETTINGS["Settings and hotkey changes<br/>application/"]
    SETTINGS --> RULES["Settings · alerts · launcher · versioning<br/>rules/"]
    ADAPTERS --> RULES
    UI --> APP
    UI --> WIRE
    WIRE --> APP
    WIRE --> ADAPTERS
    APP --> DOMAIN
    APP --> PORTS
    ADAPTERS -. implement .-> PORTS
    ADAPTERS --> STORAGE
    STORAGE --> PORTS
    STRIP --> WINDOWS["Windows probe<br/>windows_shell.py"]
    STRIP --> PLAN["Placement rules<br/>taskbar_layout.py"]
```

The bar, floating dial and previews share quota selection and labels in `quota_view.py` and Qt drawing in `quota_paint.py`. Tests check relative imports for cycles. The 0.2.0-alpha.4 portable folder measured 71.5 MiB before inventory generation, including 43.6 MiB of PySide6.

Display rules live in `display_options.py`, QSettings persistence in `display_store.py`, and Windows tray detection in `windows_shell.py` and placement in `taskbar_layout.py`. The classic preview uses the same `BarCanvas` as the live bar.

```text
UsageDesk/
├── src/usagedesk/
│   ├── rules/               # settings, notifications, usage readings, launch targets, SemVer
│   ├── application/         # settings changes, shortcut registration and rollback
│   ├── adapters/            # GitHub, announcements, provider payloads, Windows, diagnostics
│   ├── usage_service.py     # scheduling, retries, sessions and connections
│   ├── ports.py             # provider, vault and notification contracts
│   ├── domain.py            # QuotaLimit, SmartRefreshPolicy, ResetVerificationSchedule, RefreshPolicy, backoff
│   ├── formatting.py        # Single Source of Truth for colors, shapes, countdowns, clock formats, spring math
│   ├── notifications.py     # Alert state and notification delivery
│   ├── pace.py              # Elapsed & weekdays-only (TZ/DST) pace math, label collision avoidance, PaceGraphWidget
│   ├── redactor.py          # Entry-point redaction for session keys, cookies, Bearer, JWT, UUID, Windows paths
│   ├── applog.py            # Bounded 512 KB 2-file rotating log, 14-day retention, repeat collapse, crash scanner
│   ├── diagnostics.py       # Diagnostics tab and report export
│   ├── preferences.py       # JSON preferences and compatibility imports
│   ├── claude_cli.py / grok_cli.py            # Claude Code and Grok CLI queries
│   ├── cli_process.py       # Child process handling shared by the CLI queries
│   ├── claude_statusline.py # Restores the Claude Code status line changed by beta.12
│   ├── cli_link.py / codex_cli.py / antigravity.py   # Official CLI links & response normalization
│   ├── credentials.py / storage.py            # DPAPI store for link settings & atomic config storage
│   ├── appbar.py / monitors.py / hotkeys.py / launcher.py / cpu.py  # Windows desktop integration
│   └── bar.py / ui.py / usage_ui.py / data_settings_ui.py / language_ui.py / welcome_ui.py / appearance.py / shapes.py
├── tests/                   # 640 automated pytest tests (resilience, alerts, diagnostics, pace, UI, monitors, i18n)
├── scripts/                 # test.ps1, build.py, smoke_package.py, package_release.py, render_readme.py
├── licenses/                # Usage4Claude MIT, PySide6 LGPL, third-party license texts
└── .github/workflows/       # Windows CI (version sync check · Ruff · pytest)
```

### Powered By

| Technology / Module | Role in UsageDesk |
| --- | --- |
| **Python 3.13 + `uv`** | Deterministic local `.venv` provisioning pinned via `uv.lock` |
| **PySide6 (Qt 6)** | Vector `QPainterPath` gauges, Pace Graph widget, unified sidebar Settings window, system tray |
| **`httpx`** | Update checks and the optional Codex reset watch |
| **Windows DPAPI & Win32 (`pywin32`)** | Current-user encryption of link settings, AppBar docking, `WM_POWERBROADCAST` wake detection, global hotkeys, `HKCU\...\Run` autostart |
| **PyInstaller** | Deterministic Windows x64 portable folder bundle isolated from external PATH DLLs |
| **`pytest` + `Ruff` + GitHub Actions** | 640 automated tests, KO/EN AST + live widget i18n checks, version verification, and linting |

---

## 🔄 Resilience & Account Connection Flow

### Smart Refresh, Reset Verification & Backoff Flow

```text
Usage change / Window open / Manual refresh → SmartRefreshPolicy Active (1 min cadence)
  ├─ No usage delta → Gradual relaxation: 1m → 3m → 5m → 10m (or choose Fixed interval)
  ├─ Reset boundary reached → 3 short verification polls (+1s, +10s, +30s; stops as soon as reset_at shifts)
  ├─ Windows sleep/wake (WM_POWERBROADCAST) → 3-second settle delay, then automatic refresh
  └─ On error:
       • Timeout or CLI error        → Exponential backoff; manual refresh bypasses it (10s cooldown)
       • CLI signed out or missing   → Halts auto-polling & reveals Diagnostics action
       • Claude returns no plan usage → Halts auto-polling until you reconnect
```

### Connecting Accounts

> UsageDesk reads only what the official programs provide. Available items depend on the program version and your plan.

<details>
<summary><strong>Claude</strong> — Official Claude Code</summary>

1. Sign in to Claude Code with a subscription account. The terminal version and the one inside the Claude desktop app both work. **Open Claude Code sign-in** in the connection dialog also works.
2. In **Usage → Claude → Connect / reconnect**, check the detected `claude.exe` or `claude.cmd` and click **Connect current CLI account**.
3. Each query briefly runs `claude -p /usage` and reads only the structured [`usage_report`](https://code.claude.com/docs/en/agent-sdk/typescript). It does not call a model or save a conversation.
4. The 5-hour, 7-day and per-model limits appear. An account without plan limits, such as one that uses only an API key, gets a message instead of numbers.

</details>

<details>
<summary><strong>Codex</strong> — Official Codex CLI &amp; Credits</summary>

1. Under **Usage & Accounts**, select **Connect** on the Codex row or select the unlinked service name. UsageDesk checks common CLI locations and the CLI bundled with the registered Windows Codex app.
2. Select **Connect current CLI account** when the executable is found. If prompted, use **Open Codex CLI sign-in** to sign in with ChatGPT first. If the CLI is missing, follow the [official installation guide](https://learn.chatgpt.com/docs/codex/cli) and select **Search again**. Use **View or change executable path** to select the CLI's `codex.exe` or `codex.cmd` manually.
3. Each query briefly runs the [app-server](https://learn.chatgpt.com/docs/app-server) and reads `account/rateLimits/read`. The CLI's credential file is not read.
4. These are *Codex usage limits associated with your ChatGPT account*, not general ChatGPT chat limits. Available credits appear as a hexagon badge.
5. **Weekly exhaustion adjustment**: When an account's weekly limit reaches 100%, the 5-hour gauge adjusts to 0% usable remaining (`Weekly quota exhausted │ 5h`) while keeping original numbers in the tooltip.

</details>

<details>
<summary><strong>Antigravity</strong> — Official <code>agy</code> CLI Integration (Shared Model Groups)</summary>

1. Install the Antigravity CLI (`agy`) following the [official guide](https://antigravity.google/docs/getting-started) and sign in to the same Google account (Windows paths include `%USERPROFILE%\.gemini\bin\agy.exe` and `%LOCALAPPDATA%\agy\bin\agy.exe`).
2. Open `Usage → Antigravity · Google account → Connect / reconnect`, confirm auto-detection or pick `agy.exe`, and click **Connect current CLI account**.
3. Displays the exact quota groups and reset times returned by `agy usage --json` (shared Gemini, shared Claude/GPT, Argon/Neon). Never fabricates independent quotas from model names.
4. UsageDesk never reads or stores Google credentials, browser cookies, or OAuth tokens — only the CLI path and link preference are stored via DPAPI. The CLI is not bundled.

</details>

<details>
<summary><strong>Grok</strong> — Official Grok CLI</summary>

1. Install the [Grok CLI](https://github.com/xai-org/grok-build) and sign in (default Windows path: `%USERPROFILE%\.grok\bin\grok.exe`). **Open Grok CLI sign-in** in the connection dialog also works.
2. In **Usage → Grok → Connect / reconnect**, check the `grok.exe` path and click **Connect current CLI account**.
3. Each query briefly runs the CLI's agent mode and reads the account limit. The xAI user guide does not list this query, so a CLI update may change it.
4. This is *the account limit shared by Grok products*, not a Build token count. A monthly plan limit may not appear in the 5h and 7d places on the bar. Check the details in the Usage tab.

</details>

**Cursor** is not queried. **Open Cursor usage** in the Usage tab takes you to the official page.

---

## 🚀 Getting Started, Provider Matrix & Portable Build

### 1. Run & Build Options

| Mode | Requirements | Command / Output | Notes |
| --- | --- | --- | --- |
| **Quick Start (Source)** | Windows 11 x64 + [uv](https://github.com/astral-sh/uv) | `.\setup.ps1` → `.\run.cmd` | Installs Python 3.13 and pinned dependencies from `uv.lock` into local `.venv`. |
| **Portable Beta EXE Build** | Local build / standalone run | `.\build.ps1` | Builds `dist\0.2.0-beta.22\UsageDesk\` and runs the packaged smoke test. **Move the entire folder, not just the EXE.** |
| **Release Archive Packaging** | Verification & checksums | `python scripts/package_release.py` | Generates binary ZIP, corresponding source ZIP, and SHA-256 checksums. ([DISTRIBUTION.md](DISTRIBUTION.md)) |
| **Windows installer** | Windows x64 · NSIS 3.13 | `python scripts/build_installer.py` | Verifies the packaged ZIP and creates a per-user installer and its SHA-256 file. |
| **Debug UI Simulator** | Preview UI/alerts without accounts | `.\.venv\Scripts\python.exe -m usagedesk.app --debug-ui --window` | Unlocks live sliders in General settings to test gauges, Pace Graph, and badges offline. |

### 2. Provider Capability Matrix

| Capability | Claude | Codex | Antigravity | Grok |
| --- | --- | --- | --- | --- |
| **Core Quotas (5h / 7d / Weekly)** | ✅ 5h · 7d · per model | ✅ 5h · 7d | ✅ Shared groups | ✅ Weekly or monthly |
| **Credits** | — | ✅ Credits badge | — | — |
| **Pace Graph & Weekdays-Only** | ✅ Supported | ✅ Supported | ✅ Supported | ✅ Supported |
| **Windows Threshold & Reset Alerts** | ✅ Supported | ✅ Supported | ✅ Supported | ✅ Supported |
| **Data source** | Claude Code `/usage` | `codex app-server` | `agy usage --json` | `grok agent` |
| **Optional Local CPU Reading** | ✅ `claude.exe` | ✅ `codex.exe` | — | ✅ `grok.exe` |

### 3. Developer Commands

```powershell
# 1. First-time setup and launch
.\setup.ps1
.\run.cmd

# 2. Launch with the main window open / isolated data directory
.\.venv\Scripts\python.exe -m usagedesk.app --window
.\.venv\Scripts\python.exe -m usagedesk.app --data-dir .dev-data

# 3. Preview offline with the interactive Debug UI simulator
.\.venv\Scripts\python.exe -m usagedesk.app --data-dir .dev-data --debug-ui --window
```

<details>
<summary><strong>Smart App Control · Running Tests · Regenerating README Screenshots</strong></summary>

- **Smart App Control**: If Smart App Control blocks the auto-installed Python, keep the policy enabled, install signed Python 3.13 from [python.org](https://www.python.org/), and run `./setup.ps1 -Python '<path to python.exe>'`.
- **Run full test suite and linter**:
  ```powershell
  .\scripts\test.ps1
  ```
- **Regenerate README screenshots (isolated directory + synthetic data only)**:
  ```powershell
  .\.venv\Scripts\python.exe scripts/render_readme.py --language ko
  .\.venv\Scripts\python.exe scripts/render_readme.py --language en
  ```

</details>

---

## ⌨️ Hotkeys, Bar Controls & Local Files

### Toolbar Interactions & Global Hotkeys

| Control / Shortcut | Action |
| --- | --- |
| **Left-click any gauge** | Open the details window (`Usage` tab) with 15-second debounced auto-refresh |
| **Middle-click any gauge** | **1-click used ↔ remaining toggle** with damped spring arc animation |
| **Right-click a provider badge** | Refresh that provider only · Toggle used/remaining · Open official status page |
| **Right-click bar / `⋯` menu** | Move to monitor · Placement mode · Unified settings · Check for updates · Exit |
| **Left-drag anywhere on the floating full bar** | Move from a gauge, shortcut, control or empty space. Releasing after a drag saves the position without triggering a click. Top and bottom docks stay fixed. |
| **Global Hotkeys (`Hotkey settings`)** | Assign `Ctrl` / `Alt` (+ `Shift`) + key (`A–Z`, `0–9`, `F1–F11`) for Toggle Bar, Usage Window, Program Menu, and Refresh Default shortcuts are `Ctrl+Alt+B/U/P/R` respectively. You can edit, clear, or restore them. |

<details>
<summary><strong>Supported Program, Script, File &amp; Web Link Types</strong></summary>

- **Folders** can be added from Shortcuts → Add → Folder or by dropping a local folder. Launching opens File Explorer.
- **Executables**: `.exe`, `.com`, `.cmd`, `.bat`
- **Scripts & Tools**: `.py`, `.pyw`, `.ps1`, `.jar`, `.vbs`, `.vbe`, `.js`, `.jse`, `.wsf`, `.wsh`, `.msc`, `.hta`, `.ahk`
- **Shortcuts & Web Links**: `.lnk`, `.url`, `.appref-ms`, `https://...` / `http://...` (opens in default browser)
- **General Files**: HTML, PDF, Office documents, text, images, audio/video (`All files` picker for any extension)
- Long names wrap up to two lines, then progressively **reduce padding → reduce font one step → use spare width → move overflow into `+N`**.

</details>

### Local Storage Layout (`%LOCALAPPDATA%\UsageDesk\`)

| File / Directory | Purpose |
| --- | --- |
| `secrets/*.dpapi` | Current-user Windows DPAPI encrypted link status and CLI paths (`claude`, `codex`, `antigravity`, `grok`) |
| `preferences.json` | Smart/fixed refresh mode, Pace Graph & weekdays-only, clock format, onboarding & update state |
| `notifications.json` | Alert thresholds and cycle-keyed delivery records (prevents duplicate alerts across restarts) |
| `display.ini` | Bar theme, size, light/dark mode, placement, monitor identity hash, visible limits, CPU options |
| `config.json` / `hotkeys.json` / `language.json` | Registered launcher entries/folders/web links, global hotkeys, app language & theme |
| `logs/current.log`, `logs/previous.log` | Auto-redacted rotating logs (`512 KB` hard cap, 14-day retention) |

---

## ✅ Verification & Key Engineering Decisions

### Automated Verification Summary (`0.2.0-beta.22`)

| Check | Result | Scope |
| --- | --- | --- |
| **`pytest` Unit & Integration Suite** | **640 passed (0 failed)** | Smart refresh, backoff, scripted Claude, Codex and Grok CLIs, status line restore, removal of old sign-ins, notifications, redactor & rotating logs, diagnostics, Pace Graph (weekdays/DST), ring split/color modes, multi-monitor, AppBar, launcher, hotkeys |
| **KO/EN i18n AST + Live UI Check** | **PASS (100% parity)** | Verifies every `tr()` literal exists in `i18n_catalog.py` and spawns an English process checking all live widgets for zero Korean leaks |
| **Ruff Lint (`src`, `tests`, `scripts`, `packaging`)** | **0 errors · 0 warnings** | Full `E4/E7/E9/F/I/UP/B` compliance |
| **Version Sync Check** | **PASS (`0.2.0-beta.22`)** | Ensures `pyproject.toml` matches `usagedesk.__version__` (enforced in CI) |
| **GUI & Portable EXE Smoke Checks** | **PASS (exit 0)** | `--debug-ui --window --smoke-ms` and `build.ps1` → `smoke_package.py` launch & clean exit |
| **GitHub Actions Windows CI** | **Configured** | [`.github/workflows/test.yml`](.github/workflows/test.yml) — runs automatically on push & PR |

### Key Decisions & Scope Limitations

- **Official sources only**: UsageDesk reads only what official programs offer to other programs. Services without such a method get a link to their official page instead of numbers.
- **Non-destructive Diagnostics**: Live diagnostics use the same path as a normal query and never change a sign-in.
- **Known Scope & Limitations**:
  - Windows only. Top/bottom docking uses an independent AppBar rather than embedding inside the Windows Explorer taskbar.
  - UNC paths, network drives and reparse paths are unsupported.
  - Apps launched via file associations cannot be reliably tracked for process status or per-app CPU (`CPU —`).
  - Settings import/export, enterprise proxy configuration UI, and code-signed installers (MSI/NSIS) are not implemented yet.

---

## ❓ Frequently Asked Questions (FAQ)

<details>
<summary><strong>What happens if Claude or Codex exhausts its weekly quota while 5-hour capacity remains?</strong></summary>

Because the account cannot make subscription requests while the weekly limit is exhausted, UsageDesk adjusts the 5-hour gauge to **0% subscription remaining / 100% exhausted** with `Weekly quota exhausted │ 5h`. Hover tooltips retain the original server values and explain the adjustment, and normal readings resume automatically once the weekly quota resets.

</details>

<details>
<summary><strong>Why does Windows SmartScreen or Smart App Control warn about an unsigned build?</strong></summary>

Personal open-source beta builds do not include a paid EV code-signing certificate. You can inspect the source and build locally with `.\build.ps1`. If Smart App Control blocks uv's bundled Python, keep Smart App Control enabled, install signed Python 3.13 from python.org, and configure via `./setup.ps1 -Python '<official python.exe>'`.

</details>

<details>
<summary><strong>Are my tokens, cookies, or personal paths ever sent externally or written to logs?</strong></summary>

No. UsageDesk does not read or store sign-in tokens or cookies, and operates no collection server or analytics telemetry. The official CLIs talk to each service. `redactor.py` scrubs session keys, cookies, Bearer tokens, JWTs, UUIDs, and Windows `C:\Users\<name>` paths before anything reaches disk logs or exported diagnostic reports.

</details>

<details>
<summary><strong>Does 1-minute Smart Refresh cause HTTP 429 rate limits or Cloudflare blocks?</strong></summary>

When usage is unchanged, Smart Refresh automatically relaxes polling from `1m → 3m → 5m → 10m`. If a service returns HTTP `429` or a Cloudflare HTML challenge, UsageDesk preserves your existing authentication and backs off up to 30 minutes while honoring the server's `Retry-After` header.

</details>

<details>
<summary><strong>Can I switch between several accounts?</strong></summary>

Not since beta.12. UsageDesk shows the account that is currently signed in to each official program. To change it, sign in again in that program.

</details>

<details>
<summary><strong>Is this an official Windows port of Usage4Claude, and what license applies?</strong></summary>

No — UsageDesk is an independent Python/Qt Windows app inspired by [Usage4Claude](https://github.com/f-is-h/Usage4Claude) (MIT). UsageDesk's own code is released under the **MIT License**, allowing free personal and commercial use, modification, and redistribution with attribution preserved.

</details>

---

## 🔒 Privacy, Local Storage & Security Policy

- **No Stored Sign-ins**: Passwords, tokens and cookies are never read or stored. `%LOCALAPPDATA%\UsageDesk\secrets\*.dpapi` holds only link status and CLI paths, encrypted for the current Windows user and restricted to that user and SYSTEM.
- **Zero Telemetry**: Usage comes from official programs on your PC. Only the release update check and the opt-in Codex reset watch send requests, directly to their endpoints.
- **Bounded Redacted Logs**: Disk logs are capped at `512 KB` (`current.log` + `previous.log`) with 14-day automatic pruning and entry-point secret redaction.
- **Local Disconnect Scope**: Disconnecting removes only the local link. Claude Code and the Codex, Antigravity and Grok CLIs stay signed in.
- **Reporting Safely**: Never attach tokens, callback URLs, `.dpapi` files, or screenshots showing personal paths. See [SECURITY.md](SECURITY.md) for reporting guidance.

---

## 📚 Documentation Index

| Document | Description |
| --- | --- |
| [`README.md`](README.md) / [`README.en.md`](README.en.md) | Korean and English overview, showcase, architecture, and quick-start guides |
| [`DISTRIBUTION.md`](DISTRIBUTION.md) | Portable beta packaging, corresponding source archive, SHA-256 verification & licensing |
| [`RUNBOOK.md`](RUNBOOK.md) / [`RUNBOOK.en.md`](RUNBOOK.en.md) | Release preparation, public review checklist, GitHub Releases, and rollback guide (KO/EN) |
| [`SECURITY.md`](SECURITY.md) | Credential storage boundaries and security vulnerability reporting |
| [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | Pinned reference commits, adapted file list, and third-party dependency/logo notices |
| [`LICENSE`](LICENSE) | Full UsageDesk MIT License text |

---

## ⚖️ License & Acknowledgments

UsageDesk's own source code is distributed under the [**MIT License**](LICENSE).

- ✅ **Permitted**: Free personal and commercial use, copying, modification, merging, publication, and distribution
- 📌 **Condition**: Retain copyright and license notices ([`LICENSE`](LICENSE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md), [`licenses/`](licenses))
- 📦 **References & Acknowledgments**:
  - **[f-is-h/Usage4Claude](https://github.com/f-is-h/Usage4Claude)** — Menu-bar monitor concept, Claude/Codex response models, smart refresh, alerts, pace graph, diagnostics, and redacted logging patterns (MIT notice preserved)
  - **[lobehub/lobe-icons](https://github.com/lobehub/lobe-icons)** — Claude, OpenAI, and Grok SVG logos (MIT notice included)

Service names and marks belong to their respective owners. The application icon was refined from an AI-generated concept supplied by the project owner into a transparent multi-resolution ICO.
