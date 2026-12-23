"""Grok quotas through the official CLI's agent mode (_x.ai/billing).

Protocol reference: xai-org/grok-build, user guide 15-agent-mode and extensions/billing.rs.
The CLI signs in and renews its own login; no auth.json is read and no xAI address is
called here. The guide does not list the billing method, so a CLI update may change it.
"""

import math
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .cli_link import CliSession
from .cli_process import CliServer, first_valid, validate
from .domain import QuotaLimit
from .i18n import tr
from .ports import ProviderError
from .rules.reading import Snapshot

INSTALL_URL = 'https://github.com/xai-org/grok-build'
AUTH_ERROR = -32000  # Agent Client Protocol: authentication required.


def validate_cli(value):
    return validate(value, 'GROK_NOT_FOUND')


def find_cli():
    return first_valid([os.environ.get('GROK_BIN'), shutil.which('grok.exe'),
                        Path.home() / '.grok' / 'bin' / 'grok.exe'], validate_cli)


def read_billing(executable, cancel, workspace, *, timeout=30, popen=subprocess.Popen):
    with CliServer([validate_cli(executable), 'agent', '--no-leader', 'stdio'], cancel, workspace,
                   'GROK_COMMAND_FAILED', timeout=timeout, popen=popen,
                   envelope={'jsonrpc': '2.0'}, auth_error=AUTH_ERROR) as server:
        server.ask(0, 'initialize', {'protocolVersion': 1, 'clientCapabilities': {},
                                     'clientInfo': {'name': 'usagedesk', 'version': __version__}})
        return server.ask(1, '_x.ai/billing', {})


def normalize_grok(body, now=None):
    if not isinstance(body, dict):
        raise ProviderError("PARSE_ERROR")
    config = body.get("config")
    if config is None:
        raise ProviderError("USAGE_UNAVAILABLE")
    if not isinstance(config, dict):
        raise ProviderError("PARSE_ERROR")
    snapshot = Snapshot(now or datetime.now(UTC))
    percent = config.get("creditUsagePercent")
    legacy = percent is None
    partial = False
    if legacy:
        limit, used = config.get("monthlyLimit"), config.get("used")
        if not isinstance(limit, dict) or not isinstance(used, dict):
            period = config.get('currentPeriod')
            if (isinstance(period, dict) and period.get('end')
                    and period.get('type') in {'USAGE_PERIOD_TYPE_WEEKLY', 'USAGE_PERIOD_TYPE_MONTHLY'}):
                # A period-only response proves connection, not zero consumption.
                partial, legacy = True, False
            else:
                raise ProviderError("USAGE_UNAVAILABLE")

        def cents(item):
            value = item.get("val", 0)  # An explicitly empty proto Cent represents zero.
            if type(value) is int:
                return value
            if isinstance(value, str) and value.isascii() and value.isdigit():
                return int(value)
            raise ProviderError("PARSE_ERROR")

        if not partial:
            ceiling, consumed = cents(limit), cents(used)
            if ceiling <= 0 or consumed < 0:
                raise ProviderError("UNSUPPORTED")
            percent = consumed / ceiling * 100
    if not partial and (type(percent) not in (int, float) or not math.isfinite(percent) or percent < 0):
        raise ProviderError("PARSE_ERROR")
    period = config.get("currentPeriod")
    if period is not None and not isinstance(period, dict):
        raise ProviderError("PARSE_ERROR")
    period = period or {}
    weekly = period.get("type") == "USAGE_PERIOD_TYPE_WEEKLY"
    monthly = period.get("type") == "USAGE_PERIOD_TYPE_MONTHLY" or legacy
    title = tr('주간 한도') if weekly else tr('월간 한도') if monthly else tr('계정 한도')
    if config.get("isUnifiedBillingUser") is True:
        title = tr('통합 ') + title
        snapshot.notes.append(tr('Grok 제품들이 공유하는 계정 한도입니다. Build 전용 토큰 수가 아닙니다.'))
    reset = period.get("end") or config.get("billingPeriodEnd")
    moment = None
    if reset is not None:
        try:
            moment = datetime.fromisoformat(reset.replace("Z", "+00:00"))
            if moment.utcoffset() is None:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            snapshot.warnings.append(tr('초기화 시각 형식이 올바르지 않아 시각을 표시하지 않습니다.'))
            moment = None
    if partial and moment is None:
        raise ProviderError('USAGE_UNAVAILABLE')
    if partial:
        snapshot.warnings.append(tr('인증은 연결되어 있지만 서비스가 사용률을 제공하지 않았습니다. 초기화 시각만 표시합니다.'))
    snapshot.limits.append(QuotaLimit("account", title, percent, moment,
                                      604800 if weekly else None))
    snapshot.notes.append(tr('Grok CLI가 조회한 값입니다. 로그인과 인증 갱신은 CLI가 관리합니다.'))
    return snapshot


class GrokSession(CliSession):
    key = 'grok'

    def __init__(self, vault, directory, runner=read_billing):
        super().__init__(vault, directory, runner)

    def validate(self, path):
        return validate_cli(path)

    def normalize(self, body):
        return normalize_grok(body)
