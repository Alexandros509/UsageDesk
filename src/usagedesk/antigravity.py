"""Antigravity quotas through the official CLI's non-interactive usage subcommand.

Protocol reference: antigravity.google/docs/cli/commands/usage/ and
lobner/gemini-usage (command.data.groups). No OAuth client impersonation,
browser cookie extraction, model prompts, or direct Google API requests.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .cli_link import CliSession
from .cli_process import run_cli, validate
from .domain import QuotaLimit
from .i18n import tr
from .ports import ProviderError
from .rules.reading import Snapshot

INSTALL_URL = 'https://antigravity.google/docs/getting-started'


def find_cli():
    """Use the official Windows install location and absolute PATH entries."""
    candidates = [os.environ.get('AGY_BIN', ''), str(Path.home() / '.gemini' / 'bin' / 'agy.exe')]
    local = os.environ.get('LOCALAPPDATA')
    if local:
        candidates.append(str(Path(local) / 'agy' / 'bin' / 'agy.exe'))
    candidates.extend([str(Path.home() / '.local' / 'bin' / 'agy.exe'),
                       shutil.which('agy.exe') or ''])
    return next((Path(p) for p in candidates if p and Path(p).is_absolute()
                 and Path(p).is_file() and Path(p).suffix.casefold() == '.exe'), None)


def validate_cli(value):
    return validate(value, 'AGY_NOT_FOUND')


def normalize_antigravity(body, now=None):
    snapshot = Snapshot(now or datetime.now(UTC))
    if not isinstance(body, dict):
        raise ProviderError('PARSE_ERROR')
    status = body.get('status')
    if status != 'SUCCESS':
        error = body.get('error')
        code = error.get('code') if isinstance(error, dict) else error
        if code in ('UNAUTHENTICATED', 'AUTH_REQUIRED', 'NOT_LOGGED_IN'):
            raise ProviderError('AUTH_REQUIRED')
        if code in ('RESOURCE_EXHAUSTED', 'RATE_LIMITED'):
            raise ProviderError('RATE_LIMITED')
        raise ProviderError('AGY_COMMAND_FAILED')
    command = body.get('command')
    if not isinstance(command, dict):
        # Never accept an agent's generated response as authoritative usage.
        raise ProviderError('PARSE_ERROR')
    if command.get('name', 'usage') not in ('usage', '/usage', 'quota', '/quota'):
        raise ProviderError('PARSE_ERROR')
    data = command.get('data')
    groups = data.get('groups') if isinstance(data, dict) else None
    if not isinstance(groups, list) or len(groups) > 32:
        raise ProviderError('PARSE_ERROR')
    seen, pool_order = {}, {}
    for group in groups:
        if not isinstance(group, dict):
            raise ProviderError('PARSE_ERROR')
        name, buckets = group.get('name'), group.get('buckets')
        if (not isinstance(name, str) or not name.strip() or len(name) > 200
                or any(ord(c) < 32 for c in name)
                or not isinstance(buckets, list) or len(buckets) > 32):
            raise ProviderError('PARSE_ERROR')
        short = ('Claude/GPT' if 'claude' in name.casefold() and 'gpt' in name.casefold()
                 else 'Gemini' if name.casefold().strip() in ('gemini', 'gemini models')
                 else re.sub(r'^gemini\s+(?:\d+(?:\.\d+)?\s+)?', '', name, flags=re.I))
        short = short.strip()[:32]
        pool = hashlib.sha256(name.casefold().strip().encode()).hexdigest()[:16]
        pool_order.setdefault(pool, len(pool_order))
        for bucket in buckets:
            if not isinstance(bucket, dict):
                raise ProviderError('PARSE_ERROR')
            if bucket.get('enabled') is False:
                continue
            identifier = bucket.get('id')
            if not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', identifier):
                raise ProviderError('PARSE_ERROR')
            remaining = bucket.get('remaining_fraction')
            if remaining is not None and (type(remaining) not in (int, float)
                    or not math.isfinite(remaining) or not 0 <= remaining <= 1):
                raise ProviderError('PARSE_ERROR')
            window = bucket.get('window') or ''
            if not isinstance(window, str):
                raise ProviderError('PARSE_ERROR')
            window = window.casefold().replace(' ', '_')
            seconds = (18000 if window in ('5h', 'five_hour', 'five_hours', '5_hour', '5_hours')
                       else 604800 if window in ('weekly', 'week', '7d', 'seven_day', 'seven_days')
                       else None)
            period = '5h' if seconds == 18000 else '7d' if seconds == 604800 else tr('한도')
            reset = bucket.get('reset_time')
            moment = None
            if reset:
                try:
                    moment = datetime.fromisoformat(reset.replace('Z', '+00:00'))
                    if moment.utcoffset() is None:
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise ProviderError('PARSE_ERROR') from None
            quota = QuotaLimit(f'agy/{identifier}', f'{short} · {period}',
                               None if remaining is None else (1 - remaining) * 100,
                               moment, seconds)
            if identifier in seen:
                previous = seen[identifier]
                if (previous.used_percent, previous.reset_at_utc, previous.window_seconds) != (
                        quota.used_percent, quota.reset_at_utc, quota.window_seconds):
                    raise ProviderError('PARSE_ERROR')
                continue  # The same explicitly identified shared bucket is shown once.
            seen[identifier] = quota
            snapshot.quota_groups[quota.key] = pool
            snapshot.limits.append(quota)
    if not snapshot.limits:
        raise ProviderError('USAGE_UNAVAILABLE')
    snapshot.limits.sort(key=lambda q: (pool_order[snapshot.quota_groups[q.key]],
                                        {18000: 0, 604800: 1}.get(q.window_seconds, 2)))
    snapshot.notes.append(tr('Antigravity 계정 한도입니다. Gemini 웹·앱, 개인 Claude·Codex 한도와 합산하지 않습니다.'))
    snapshot.notes.append(tr('공유 그룹은 한 번만 표시하며, 별도 Argon·Neon 한도는 CLI가 제공한 경우에만 표시합니다.'))
    return snapshot


def check_network():
    """Probe only the TCP route, never send credentials or an OAuth request."""
    host, port = 'oauth2.googleapis.com', 443
    proxy = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
    try:
        if proxy:
            target = urlsplit(proxy if '://' in proxy else 'http://' + proxy)
            if target.hostname:
                host, port = target.hostname, target.port or (443 if target.scheme == 'https' else 80)
        with socket.create_connection((host, port), timeout=2):
            pass
    except (OSError, ValueError):
        raise ProviderError('OFFLINE') from None


def _environment():
    # Undocumented CLI switch; only the literal 'true' disables its background updater.
    return {**os.environ, 'AGY_CLI_DISABLE_AUTO_UPDATE': 'true'}


@lru_cache(maxsize=4)
def _require_usage(path, modified_ns, cancel, workspace, timeout, popen):
    """Only cache successful probes. An older CLI must never treat 'usage' as a prompt."""
    code, help_text = run_cli([path, '--help'], cancel, workspace, 'AGY_COMMAND_FAILED',
                              timeout=min(timeout, 5), env=_environment(), popen=popen, capture_error=True)
    if code or not re.search(rb'(?m)^\s*usage[ \t]+', help_text):
        raise ProviderError('AGY_UPDATE_REQUIRED')


def read_usage(executable, cancel, workspace, *, timeout=30, popen=subprocess.Popen):
    path = validate_cli(executable)
    if cancel.is_set():
        raise ProviderError('CANCELLED')
    check_network()
    try:
        modified_ns = path.stat().st_mtime_ns
    except OSError:
        raise ProviderError('AGY_NOT_FOUND') from None
    _require_usage(path, modified_ns, cancel, workspace, timeout, popen)
    # Never fall back to print mode: a failed silent refresh can start browser OAuth.
    code, output = run_cli([path, 'usage', '--json'], cancel, workspace, 'AGY_COMMAND_FAILED',
                           timeout=timeout, env=_environment(), popen=popen, capture_error=True)
    if code:
        message = output.lower()
        if b'please sign in to view account usage' in message:
            raise ProviderError('AUTH_REQUIRED')
        if b'unknown subcommand: usage' in message:
            raise ProviderError('AGY_UPDATE_REQUIRED')
        if any(e in message for e in (b'no such host', b'network is unreachable', b'connection refused')):
            raise ProviderError('OFFLINE')
    try:
        body = json.loads(output)
    except (ValueError, UnicodeError):
        raise ProviderError('AGY_COMMAND_FAILED' if code else 'PARSE_ERROR') from None
    if code and isinstance(body, dict) and body.get('status') == 'SUCCESS':
        raise ProviderError('AGY_COMMAND_FAILED')
    return body


class AntigravitySession(CliSession):
    key = 'antigravity'

    def __init__(self, vault, directory, runner=read_usage):
        super().__init__(vault, directory, runner)

    def validate(self, path):
        return validate_cli(path)

    def normalize(self, body):
        return normalize_antigravity(body)
