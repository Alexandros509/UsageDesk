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

COLORS = ('#52cdb3', '#639bff', '#ba85fa', '#ee9265', '#ed729b', '#dfad43', '#64b870', '#929cba')
READERS = {
    'claude': (claude_cli.read_report, claude_cli.normalize_claude),
    'codex': (codex_cli.read_limits, codex_cli.normalize_codex),
    'antigravity': (antigravity.read_usage, antigravity.normalize_antigravity),
    'grok': (grok_cli.read_billing, grok_cli.normalize_grok),
}


def local(ko, en):
    return ko if language() == 'ko' else en


@dataclass(frozen=True)
class Profile:
    provider: str
    uid: str
    name: str
    color: str
    path: str = ''
    enabled: bool = True
    modes: tuple = ('classic', 'capsule', 'tray', 'orbit', 'taskbar')

    @property
    def original(self):
        return self.uid == self.provider


def environment(provider, folder, source=None):
    """Build a child-only environment. Never inherit a provider login override."""
    env = {k: v for k, v in (os.environ if source is None else source).items()
           if not k.upper().startswith(('ANTHROPIC_', 'OPENAI_', 'CODEX_', 'GROK_', 'XAI_',
                                       'AGY_', 'GEMINI_', 'GOOGLE_', 'ANTIGRAVITY_', 'CLAUDE_'))
           or k.upper() == 'CLAUDE_CODE_GIT_BASH_PATH'}
    path = str(folder)
    if provider == 'antigravity':
        env.update(USERPROFILE=path, HOME=path, AGY_CLI_FORCE_FILE_TOKEN_STORAGE='1',
                   AGY_CLI_DISABLE_AUTO_UPDATE='true')
    else:
        env[{'claude': 'CLAUDE_CONFIG_DIR', 'codex': 'CODEX_HOME', 'grok': 'GROK_HOME'}[provider]] = path
    return env


def isolated_process(provider, home, command, **kwargs):
    kwargs['env'] = environment(provider, home, kwargs.get('env'))
    return subprocess.Popen(command, **kwargs)


class Profiles:
    def __init__(self, pane, vault=None):
        self.pane = pane
        self.root = pane.directory / 'profiles'
        self.vault = vault or CredentialVault(self.root)
        self.rows = [Profile(k, k, local('기본', 'Default'), COLORS[i]) for i, k in enumerate(SERVICES)]
        self.settings = {}
        self.policies, self.cancel, self.values, self.errors = {}, {}, {}, {}
        self.broken = False
        self.revision = 0
        try:
            saved = self.vault.load('profiles')
            if saved:
                self.rows = [Profile(**item) for item in saved['rows']]
                self.settings = saved['settings']
                self.validate(self.rows)
        except (ProviderError, KeyError, ValueError, TypeError):
            self.broken = True
            self.rows = [Profile(k, k, local('기본', 'Default'), COLORS[i]) for i, k in enumerate(SERVICES)]
            self.settings = {}
        for row in self.rows:
            if not row.original:
                self.restart(row.uid)

    @staticmethod
    def validate(rows):
        if len({a.uid for a in rows}) != len(rows) or {a.uid for a in rows if a.original} != set(SERVICES):
            raise ValueError
        aliases = set()
        for a in rows:
            key = a.provider, a.name.strip().casefold()
            if (not key[1] or key in aliases or a.provider not in SERVICES or a.color not in COLORS
                    or not (a.original or re.fullmatch('[0-9a-f]{32}', a.uid))):
                raise ValueError
            aliases.add(key)

    def save(self, rows, settings=None):
        if self.broken:
            raise ProviderError('STORAGE_ERROR')
        self.validate(rows)
        settings = self.settings if settings is None else settings
        payload = {'rows': [asdict(a) for a in rows], 'settings': settings}
        if len(json.dumps(payload)) > 58000:
            raise ValueError
        self.vault.save('profiles', payload)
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
        if a.original or not re.fullmatch('[0-9a-f]{32}', a.uid):
            raise ValueError
        folder = self.root / a.uid
        if any(p.is_symlink() or p.is_junction() for p in (self.root, folder)):
            raise ProviderError('STORAGE_ERROR')
        folder.mkdir(parents=True, exist_ok=True)
        self.vault._protect_acl(folder, True)
        if a.provider == 'codex':
            config = folder / 'config.toml'
            if not config.exists():
                with config.open('x', encoding='utf8') as stream:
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
            identity = getattr(self.snapshot(a), 'identity', None)
            if not identity:
                continue
            if identity in seen:
                self.values.pop(a.uid, None)
                self.errors[a.uid] = 'DUPLICATE_ACCOUNT'
                self.policies[a.uid].halted = True
            seen.add(identity)

    def read(self, a, cancel):
        folder = self.home(a)
        read, normalize = READERS[a.provider]
        return normalize(read(Path(a.path), cancel, folder / 'workspace',
                              popen=partial(isolated_process, a.provider, folder)))

    def poll(self, manual=False, only=None):
        from .usage_ui import Task
        if self.pane.closed or self.pane.debug_config.enabled:
            return
        for a in self.rows:
            key = a.uid
            if (a.original or not a.enabled or (only and key != only) or key in self.pane.tasks
                    or (a.provider == 'antigravity' and self.pane.wake_timer.isActive())):
                continue
            policy = self.policies[key]
            if policy.begin(time.monotonic(), manual) is None:
                continue
            task = Task(key, self.cancel[key], 'profile', partial(self.read, a, self.cancel[key]))
            task.signals.done.connect(self.pane.completed)
            self.pane.tasks[key] = task
            self.pane.pool.start(task)

    def complete(self, task, value, error):
        uid = task.key
        if self.cancel.get(uid) is not task.epoch:
            return
        policy = self.policies[uid]
        policy.finish(policy.generation, time.monotonic(), error.code if error else None,
                      interval=self.pane._effective_interval())
        if error:
            self.errors[uid] = error.code
            if error.code in ('AGY_UPDATE_REQUIRED', 'CLAUDE_REPORT_MISSING', 'STORAGE_ERROR'):
                policy.halted = True
        else:
            self.values[uid] = value
            self.errors.pop(uid, None)
            self.deduplicate(next(a.provider for a in self.rows if a.uid == uid))
        self.changed()
