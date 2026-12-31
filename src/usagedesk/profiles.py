"""Account links. The original four connections always remain owned by UsageService."""

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, replace
from functools import partial
from pathlib import Path
from uuid import uuid4

from . import antigravity, claude_cli, codex_cli, grok_cli
from .credentials import CredentialVault
from .domain import RefreshPolicy
from .messages import language
from .ports import ProviderError
from .quota_view import SERVICES, service_pairs

COLORS = ("#52cdb3", "#639bff", "#ba85fa", "#ee9265", "#ed729b", "#dfad43", "#64b870", "#929cba")
READERS = {
    "claude": (claude_cli.read_report, claude_cli.normalize_claude),
    "codex": (codex_cli.read_limits, codex_cli.normalize_codex),
    "antigravity": (antigravity.read_usage, antigravity.normalize_antigravity),
    "grok": (grok_cli.read_billing, grok_cli.normalize_grok),
}


def local(ko, en):
    return ko if language() == "ko" else en


@dataclass(frozen=True)
class Profile:
    provider: str
    uid: str
    name: str
    color: str
    path: str = ""
    enabled: bool = True
    modes: tuple = ("classic", "capsule", "tray", "orbit", "taskbar")

    @property
    def original(self):
        return self.uid == self.provider


def environment(provider, folder, source=None):
    """Build a child-only environment. Never inherit a provider login override."""
    env = {
        k: v
        for k, v in (os.environ if source is None else source).items()
        if not k.upper().startswith(
            (
                "ANTHROPIC_",
                "OPENAI_",
                "CODEX_",
                "GROK_",
                "XAI_",
                "AGY_",
                "GEMINI_",
                "GOOGLE_",
                "ANTIGRAVITY_",
                "CLAUDE_",
            )
        )
        or k.upper() == "CLAUDE_CODE_GIT_BASH_PATH"
    }
    path = str(folder)
    if provider == "antigravity":
        env.update(
            USERPROFILE=path,
            HOME=path,
            AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1",
            AGY_CLI_DISABLE_AUTO_UPDATE="true",
        )
    else:
        env[
            {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME", "grok": "GROK_HOME"}[provider]
        ] = path
    return env


def isolated_process(provider, home, command, **kwargs):
    kwargs["env"] = environment(provider, home, kwargs.get("env"))
    return subprocess.Popen(command, **kwargs)


class Profiles:
    def __init__(self, pane, vault=None):
        from .history import History

        self.history = History(pane.directory)
        self.history_error = False
        self.warned = {}
        self.pane = pane
        self.root = pane.directory / "profiles"
        self.vault = vault or CredentialVault(self.root)
        self.rows = [
            Profile(k, k, local("기본", "Default"), COLORS[i]) for i, k in enumerate(SERVICES)
        ]
        self.settings = {}
        self.policies, self.cancel, self.values, self.errors = {}, {}, {}, {}
        self.broken = False
        self.revision = 0
        self.previous, self.recent, self.selection = {}, {}, {}
        self.identities = {}
        try:
            saved = self.vault.load("profiles")
            if saved:
                self.rows = [Profile(**item) for item in saved["rows"]]
                self.settings = saved["settings"]
                self.validate(self.rows)
        except (ProviderError, KeyError, ValueError, TypeError):
            self.broken = True
            self.rows = [
                Profile(k, k, local("기본", "Default"), COLORS[i]) for i, k in enumerate(SERVICES)
            ]
            self.settings = {}
        for row in self.rows:
            if not row.original:
                self.restart(row.uid)

    @staticmethod
    def validate(rows):
        if len({a.uid for a in rows}) != len(rows) or {a.uid for a in rows if a.original} != set(
            SERVICES
        ):
            raise ValueError
        aliases = set()
        for a in rows:
            key = a.provider, a.name.strip().casefold()
            if (
                not key[1]
                or key in aliases
                or a.provider not in SERVICES
                or a.color not in COLORS
                or not (a.original or re.fullmatch("[0-9a-f]{32}", a.uid))
            ):
                raise ValueError
            aliases.add(key)

    def save(self, rows, settings=None):
        if self.broken:
            raise ProviderError("STORAGE_ERROR")
        self.validate(rows)
        settings = self.settings if settings is None else settings
        payload = {"rows": [asdict(a) for a in rows], "settings": settings}
        if len(json.dumps(payload)) > 58000:
            raise ValueError
        self.vault.save("profiles", payload)
        previous = {a.uid: a for a in self.rows}
        self.rows, self.settings = rows, settings
        for uid in list(self.policies):
            if not any(a.uid == uid for a in rows):
                self.cancel.pop(uid).set()
                self.policies.pop(uid)
                self.values.pop(uid, None)
                self.errors.pop(uid, None)
        for a in rows:
            old = previous.get(a.uid)
            if not a.original and (not old or (old.path, old.enabled) != (a.path, a.enabled)):
                self.restart(a.uid)
        self.changed()

    def changed(self):
        self.revision += 1
        self.pane.changed.emit()

    def update(self, row, **changes):
        self.save([replace(a, **changes) if a.uid == row.uid else a for a in self.rows])

    def new(self, provider, name, color):
        row = Profile(provider, uuid4().hex, name.strip(), color)
        self.validate([*self.rows, row])
        return row

    def home(self, a):
        if a.original or not re.fullmatch("[0-9a-f]{32}", a.uid):
            raise ValueError
        folder = self.root / a.uid
        if any(p.is_symlink() or p.is_junction() for p in (self.root, folder)):
            raise ProviderError("STORAGE_ERROR")
        folder.mkdir(parents=True, exist_ok=True)
        self.vault._protect_acl(folder, True)
        if a.provider == "codex":
            config = folder / "config.toml"
            if not config.exists():
                with config.open("x", encoding="utf8") as stream:
                    stream.write('cli_auth_credentials_store = "file"\n')
        return folder

    def rows_for(self, provider):
        return [a for a in self.rows if a.provider == provider]

    def snapshot(self, a):
        return self.pane.snapshots.get(a.provider) if a.original else self.values.get(a.uid)

    def error(self, a):
        return self.pane.errors.get(a.provider) if a.original else self.errors.get(a.uid)

    def pair(self, a):
        return service_pairs({a.provider: self.snapshot(a)}, {}, {})[a.provider]

    def restart(self, uid):
        if uid in self.cancel:
            self.cancel[uid].set()
        self.cancel[uid] = threading.Event()
        self.policies[uid] = RefreshPolicy()
        self.policies[uid].reconnect()
        self.errors.pop(uid, None)
        self.values.pop(uid, None)

    def deduplicate(self, provider):
        seen = set()
        for a in sorted(self.rows_for(provider), key=lambda a: not a.original):
            identity = getattr(self.snapshot(a), "identity", None)
            if not identity:
                continue
            if identity in seen:
                self.values.pop(a.uid, None)
                self.errors[a.uid] = "DUPLICATE_ACCOUNT"
                self.policies[a.uid].halted = True
            seen.add(identity)

    def read(self, a, cancel):
        folder = self.home(a)
        read, normalize = READERS[a.provider]
        return normalize(
            read(
                Path(a.path),
                cancel,
                folder / "workspace",
                popen=partial(isolated_process, a.provider, folder),
            )
        )

    def poll(self, manual=False, only=None):
        if self.pane.closed or self.pane.debug_config.enabled:
            return
        for a in self.rows:
            key = a.uid
            if (
                a.original
                or not a.enabled
                or (only and key != only)
                or key in self.pane.tasks
                or (a.provider == "antigravity" and self.pane.wake_timer.isActive())
            ):
                continue
            policy = self.policies[key]
            if policy.begin(time.monotonic(), manual) is None:
                continue
            task = self.pane.profile_task(
                key, self.cancel[key], "profile", partial(self.read, a, self.cancel[key])
            )
            task.signals.done.connect(self.pane.completed)
            self.pane.tasks[key] = task
            self.pane.pool.start(task)

    def complete(self, task, value, error):
        uid = task.key
        if self.cancel.get(uid) is not task.epoch:
            return
        policy = self.policies[uid]
        policy.finish(
            policy.generation,
            time.monotonic(),
            error.code if error else None,
            interval=self.pane._effective_interval(),
        )
        if error:
            self.errors[uid] = error.code
            if error.code in ("AGY_UPDATE_REQUIRED", "CLAUDE_REPORT_MISSING", "STORAGE_ERROR"):
                policy.halted = True
        else:
            self.values[uid] = value
            self.errors.pop(uid, None)
            a = next(x for x in self.rows if x.uid == uid)
            self.deduplicate(a.provider)
            if not self.error(a):
                self.observe(a, value)
        self.changed()

    def observe(self, a, snapshot):
        import sqlite3

        if getattr(getattr(self.pane, "debug_config", None), "enabled", False):
            return
        try:
            self.history.record(a, snapshot)
            if self.settings.get("warn"):
                self.warn(a)
            self.history_error = False
        except (sqlite3.Error, OSError):
            self.history_error = True
        if snapshot.identity:
            if self.identities.get(a.uid) != snapshot.identity:
                self.previous = {k: v for k, v in self.previous.items() if k[0] != a.uid}
                self.recent.pop(a.uid, None)
            self.identities[a.uid] = snapshot.identity
        for q in snapshot.limits:
            if q.used_percent is None:
                continue
            key = a.uid, q.key
            old = self.previous.get(key)
            if old and old.reset_at_utc == q.reset_at_utc and q.used_percent > old.used_percent:
                self.recent[a.uid] = time.monotonic()
            self.previous[key] = q

    def active(self, key, mode):
        return [a for a in self.rows_for(key) if a.enabled and (not mode or mode in a.modes)]

    def choose(self, key, mode, now=None):
        rows = self.active(key, mode)
        method = self.settings.get("policy_" + key, "manual")
        if method == "manual":
            return next(
                (a for a in rows if a.uid == self.settings.get(key, key)), next(iter(rows), None)
            )
        scores = {}
        for a in rows:
            if self.error(a):
                continue
            pair = self.pair(a)
            limits = [pair.week] if method == "weekly" else [pair.five, pair.week]
            values = [q.remaining_percent for q in limits if q and q.remaining_percent is not None]
            if values:
                scores[a.uid] = self.recent.get(a.uid, 0) if method == "recent" else min(values)
        if not scores:
            return None
        now = time.monotonic() if now is None else now
        index = key, mode, method
        old, last = self.selection.get(index, (None, 0))
        best = max(scores, key=scores.get)
        if old in scores and (
            now - last < self.settings.get("cooldown", 5) * 60
            or method != "recent"
            and scores[best] - scores[old] < self.settings.get("gap", 5)
        ):
            best = old
        if old != best:
            self.selection[index] = best, now
        return next(a for a in rows if a.uid == best)

    def title(self, a, label):
        return label + (" · " + a.name if len(self.active(a.provider, None)) > 1 else "")

    def ribbons(self, mode, options, select, initial):
        from .quota_view import display_pairs

        result = []
        for key in SERVICES:
            for a in self.active(key, mode):
                pairs = (
                    [p for p in initial if p.provider == key]
                    if a.original
                    else display_pairs(
                        {key: self.snapshot(a)},
                        options,
                        select,
                        {key: self.error(a) or ""},
                        (key,),
                        mode,
                    )
                )
                for p in pairs:
                    result.append(
                        replace(
                            p,
                            label=self.title(a, p.label),
                            key=p.key if a.original else a.uid + ":" + p.key,
                        )
                    )
        return result

    def slots(self, mode, options, initial):
        from .quota_view import filtered_services

        result = {}
        for key in SERVICES:
            primary = self.choose(key, mode)
            split = mode == "taskbar" and self.settings.get("split")
            for a in self.active(key, mode):
                if mode == "taskbar" and not split and a != primary:
                    continue
                p = (
                    initial[key]
                    if a.original
                    else filtered_services({key: self.pair(a)}, options, mode)[key]
                )
                slot = key if (a.original if split else a == primary) else key + "." + a.uid
                result[slot] = replace(p, key="service:" + slot, label=self.title(a, p.label))
        return result

    def tray_choice(self, pairs):
        candidates = []
        for k in SERVICES:
            a = self.choose(k, "tray")
            if a:
                for p in pairs:
                    if p.key.startswith(a.uid + ":"):
                        if self.settings.get("tray") == k:
                            return [p]
                        candidates.append(p)
        return candidates or pairs

    def warn(self, a):
        from .history import pace, projection

        owner = self.pane.window()
        if not hasattr(owner, "show_tray_notification"):
            return
        for key in self.history.keys():
            if key[0] != a.uid:
                continue
            rows = self.history.read(key)
            if not rows:
                continue
            t, u, r = rows[-1]
            if not r or r <= time.time() or u >= 100 or abs(time.time() - t) > 900:
                continue
            eta = projection(rows, pace(rows, 60))[2]
            if eta and self.warned.get(key) != r:
                owner.show_tray_notification(
                    SERVICES[a.provider] + " · " + a.name,
                    key[3]
                    + local(" · 초기화 전 소진 예상 ", " · Projected depletion ")
                    + time.strftime("%m/%d %H:%M", time.localtime(eta)),
                )
                self.warned[key] = r

    def balances(self, provider):
        result = {}
        for a in self.active(provider, None):
            snapshot = self.snapshot(a)
            if (
                self.error(a)
                or not snapshot
                or abs(time.time() - snapshot.fetched_at.timestamp()) > 1800
            ):
                continue
            pair = self.pair(a)
            limits = [q for q in (pair.five, pair.week) if q]
            if not limits or any(
                q.remaining_percent is None
                or (q.reset_at_utc and q.reset_at_utc.timestamp() <= time.time())
                for q in limits
            ):
                continue
            result[a.uid] = min(q.remaining_percent for q in limits)
        return result

    def suggested(self, uid, provider):
        balances = self.balances(provider)
        if uid not in balances:
            return None
        best = max(balances, key=balances.get)
        if balances[best] <= balances[uid]:
            return None
        return next(a.name for a in self.rows if a.uid == best), balances[best]
