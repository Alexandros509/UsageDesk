"""Claude quotas from the /usage command of the official Claude Code program.

Reference: code.claude.com/docs/en/agent-sdk/typescript (SDKUsageReport, experimental).
Claude Code answers /usage itself, without a model call. It owns the sign-in; no token
or credential file is read and no Anthropic address is called here.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .adapters.usage_payload import normalize_usage
from .claude_statusline import undo_status_line
from .cli_link import CliSession
from .cli_process import first_valid, run_cli, validate
from .ports import ProviderError

INSTALL_URL = 'https://code.claude.com/docs/en/setup'
ARGUMENTS = ('-p', '/usage', '--output-format', 'stream-json', '--verbose', '--no-session-persistence',
             '--safe-mode', '--strict-mcp-config', '--tools', '')
# An API key or a parent Claude Code session would replace the plan sign-in that has the limits.
KEEP = {'CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_GIT_BASH_PATH'}


def bundled():
    """Newest Claude Code that the Claude desktop app keeps for its Code tab."""
    def version(path):
        return [int(n) for n in re.findall(r'\d+', path.parts[-3])]
    root = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'Claude-Data'
    return sorted(root.glob('*/claude-code/*/*/claude.exe'), key=version, reverse=True)


def validate_cli(value):
    return validate(value, 'CLAUDE_NOT_FOUND', ('.exe', '.cmd'))


def find_cli():
    return first_valid([shutil.which('claude.exe'), shutil.which('claude.cmd'),
                        Path.home() / '.local' / 'bin' / 'claude.exe', *bundled()], validate_cli)


def read_report(executable, cancel, workspace, *, timeout=45, popen=subprocess.Popen):
    env = {k: v for k, v in os.environ.items()
           if k.upper() in KEEP or not k.upper().startswith(('CLAUDE', 'ANTHROPIC_'))}
    code, output = run_cli([validate_cli(executable), *ARGUMENTS], cancel, workspace,
                           'CLAUDE_COMMAND_FAILED', timeout=timeout, env=env, popen=popen)
    report = result = None
    try:
        for line in output.splitlines():
            message = json.loads(line) if line.strip() else {}
            if message.get('type') == 'assistant':
                report = message.get('usage_report') or report
            elif message.get('type') == 'result':
                result = message
    except (ValueError, AttributeError):
        raise ProviderError('CLAUDE_COMMAND_FAILED' if code else 'PARSE_ERROR') from None
    if result is None:
        raise ProviderError('CLAUDE_COMMAND_FAILED')
    # Signed out, an API key, or a version without the report. An old version may even have
    # sent /usage to a model, so the service stops here instead of asking again.
    if report is None and not result.get('num_turns') and (code or result.get('is_error')):
        raise ProviderError('CLAUDE_COMMAND_FAILED')
    if report is None or result.get('num_turns'):
        raise ProviderError('CLAUDE_REPORT_MISSING')
    return report


def normalize_claude(report, now=None):
    if not isinstance(report, dict):
        raise ProviderError('PARSE_ERROR')
    limits = report.get('rate_limits')
    if limits is None:
        raise ProviderError('USAGE_UNAVAILABLE')
    if not isinstance(limits, dict):
        raise ProviderError('PARSE_ERROR')
    if not limits.get('limits'):
        raise ProviderError('USAGE_UNAVAILABLE')
    snapshot = normalize_usage('claude', limits, now)
    if not snapshot.limits:
        raise ProviderError('PARSE_ERROR')
    return snapshot


class ClaudeSession(CliSession):
    key = 'claude'

    def __init__(self, vault, directory, runner=read_report):
        super().__init__(vault, directory, runner)

    def validate(self, path):
        return validate_cli(path)

    def normalize(self, body):
        return normalize_claude(body)

    def restore(self, epoch):
        with self.lock:
            self.check(epoch)
            moved = undo_status_line(self.vault, self.directory)  # Connected by beta.12.
            if moved:
                self.vault.delete(self.key)
                path = find_cli()
                if path is None:
                    raise ProviderError('CLAUDE_NOT_FOUND')
                self.vault.save(self.key, {'cli_link': True, 'cli_path': str(path)})
            return super().restore(epoch)

    def connect(self, epoch, path):
        with self.lock:
            self.check(epoch)
            undo_status_line(self.vault, self.directory)
        return super().connect(epoch, path)

    def reset(self, delete=False):
        with self.lock:
            if delete:
                undo_status_line(self.vault, self.directory)
            return super().reset(delete)

    def fetch(self, epoch):
        with self.lock:
            self.check(epoch)
            # The desktop app keeps its copy in a folder named after the version.
            if self.cli_path is not None and not self.cli_path.is_file():
                self.cli_path = find_cli() or self.cli_path
        return super().fetch(epoch)
