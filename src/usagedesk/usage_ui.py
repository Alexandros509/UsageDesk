from __future__ import annotations

import subprocess
import time
from datetime import UTC, datetime
from types import SimpleNamespace

from PySide6.QtCore import (
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import antigravity, claude_cli, codex_cli, grok_cli
from .applog import AppLog
from .formatting import PROVIDER_NAMES, format_clock_time
from .i18n import tr
from .ports import ProviderError
from .preferences import (
    AppPreferences,
    CodexAnnouncementService,
    CodexResetAnnouncement,
    DebugSimulationConfig,
    build_debug_snapshots,
)
from .profiles import Profiles, local
from .usage_adapters import create_usage_service, dismiss_notice
from .usage_rows import UsageRows, label

MESSAGES = {
    "AGY_NOT_FOUND": tr("Antigravity CLI를 찾지 못했습니다. agy.exe 설치 경로를 선택하세요."),
    "AGY_UPDATE_REQUIRED": tr("자동 조회에 agy usage가 필요합니다. Antigravity CLI를 업데이트한 뒤 다시 연결하세요."),
    "OFFLINE": tr("네트워크에 연결할 수 없습니다. 잠시 후 자동으로 다시 시도합니다."),
    "AGY_COMMAND_FAILED": tr(
        "Antigravity CLI 조회에 실패했습니다. CLI에서 로그인과 agy usage 동작을 확인하세요."
    ),
    "CODEX_NOT_FOUND": tr("Codex CLI를 찾지 못했습니다. codex.exe 또는 codex.cmd 경로를 선택하세요."),
    "CODEX_COMMAND_FAILED": tr(
        "Codex CLI 조회에 실패했습니다. CLI를 최신 버전으로 업데이트하고 ChatGPT 계정으로 로그인했는지 확인하세요."
    ),
    "CLAUDE_NOT_FOUND": tr("Claude Code를 찾지 못했습니다. claude.exe 또는 claude.cmd 경로를 선택하세요."),
    "CLAUDE_COMMAND_FAILED": tr(
        "Claude Code 조회에 실패했습니다. Claude Code를 최신 버전으로 업데이트하고 다시 시도하세요."
    ),
    "CLAUDE_REPORT_MISSING": tr(
        "Claude Code가 요금제 사용량을 주지 않아 조회를 멈췄습니다. 구독 계정으로 로그인했는지, 최신 버전인지 확인한 뒤 다시 연결하세요."
    ),
    "GROK_NOT_FOUND": tr("Grok CLI를 찾지 못했습니다. grok.exe 경로를 선택하세요."),
    "GROK_COMMAND_FAILED": tr(
        "Grok CLI 조회에 실패했습니다. CLI를 최신 버전으로 업데이트하고 다시 시도하세요."
    ),
    "CLAUDE_SETTINGS_INVALID": tr(
        "Claude Code 설정 파일을 읽을 수 없습니다. settings.json 형식을 확인하세요. 파일은 바꾸지 않았습니다."
    ),
    "CLAUDE_SETTINGS_WRITE": tr(
        "이전 버전이 바꾼 Claude Code 상태 줄 설정을 되돌리지 못했습니다. 파일 권한을 확인하세요."
    ),
    "CLAUDE_BACKUP_INVALID": tr(
        "원래 상태 줄 기록(previous.json)을 읽을 수 없습니다. Claude Code settings.json의 statusLine 항목을 직접 고치거나 지운 뒤 다시 시도하세요."
    ),
    "AUTH_REQUIRED": tr("공식 CLI에 로그인되어 있지 않습니다. CLI에서 로그인한 뒤 다시 연결하세요."),
    "RATE_LIMITED": tr("요청 제한 · 서버 대기 시간 후 재시도합니다."),
    "TIMEOUT": tr("응답 시간이 초과되었습니다."),
    "PARSE_ERROR": tr("응답 형식이 예상과 다릅니다. 마지막 성공 데이터를 유지합니다."),
    "UNSUPPORTED": tr("계정에서 표시할 사용량 데이터를 제공하지 않았습니다."),
    "USAGE_UNAVAILABLE": tr("인증 연결됨 · 서비스가 현재 사용률을 제공하지 않습니다."),
    "STORAGE_ERROR": tr(
        "자격 증명 암호화·읽기·삭제에 실패했습니다. 다시 연결하세요. 삭제 실패 시 저장 파일이 남을 수 있습니다."
    ),
    "INTERNAL_ERROR": tr("처리에 실패했습니다. 다시 시도하세요."),
}

AUTH_ACTION_ERRORS = frozenset({
    "AUTH_REQUIRED",
    "AGY_NOT_FOUND",
    "AGY_UPDATE_REQUIRED",
    "CODEX_NOT_FOUND",
    "CODEX_COMMAND_FAILED",
    "CLAUDE_NOT_FOUND",
    "CLAUDE_COMMAND_FAILED",
    "CLAUDE_REPORT_MISSING",
    "GROK_NOT_FOUND",
    "GROK_COMMAND_FAILED",
    "CLAUDE_SETTINGS_INVALID",
    "CLAUDE_SETTINGS_WRITE",
    "CLAUDE_BACKUP_INVALID",
    "STORAGE_ERROR",
})
MIN_REFRESH_FEEDBACK_SECONDS = 0.8
CURSOR_USAGE_URL = "https://cursor.com/dashboard?tab=usage"


class Signals(QObject):
    done = Signal(object)


class Task(QRunnable):
    def __init__(self, key, epoch, kind, operation):
        super().__init__()
        self.key, self.epoch, self.kind, self.operation = key, epoch, kind, operation
        self.signals = Signals()

    def run(self):
        try:
            result, error = self.operation(), None
        except ProviderError as exc:
            result, error = None, exc
        except Exception:
            result, error = None, ProviderError("INTERNAL_ERROR")
        self.operation = None
        self.signals.done.emit((self, result, error))


CLI_LINKS = {
    "antigravity": SimpleNamespace(
        module=antigravity,
        login=(),
        missing="AGY_NOT_FOUND",
        failed="AGY_COMMAND_FAILED",
        filter="Antigravity CLI (*.exe)",
        title=tr("Antigravity 계정 연결"),
        intro=tr(
            "공식 Antigravity CLI의 agy usage 결과로 Gemini·Argon·Neon·Claude/GPT 한도를 조회합니다. 공유 한도는 중복 표시하지 않습니다."
        ),
        privacy=tr(
            "로그인과 인증 갱신은 공식 CLI가 담당합니다. UsageDesk는 Google 비밀번호·쿠키·OAuth 토큰을 읽거나 저장하지 않고 CLI 경로와 연결 여부만 암호화해 저장합니다."
        ),
        placeholder=tr("Antigravity CLI 실행 파일 · agy.exe"),
        choose=tr("agy.exe 선택"),
        open_login=tr("Antigravity CLI 로그인 열기"),
        ready=tr("이미 Antigravity에 로그인했다면 현재 CLI 계정을 연결하세요. agy usage 조회 결과만 읽습니다."),
    ),
    "codex": SimpleNamespace(
        module=codex_cli,
        login=("login",),
        missing="CODEX_NOT_FOUND",
        failed="CODEX_COMMAND_FAILED",
        filter="Codex CLI (*.exe *.cmd)",
        title=tr("Codex 계정 연결"),
        intro=tr("공식 Codex CLI의 app-server에서 5시간·주간 한도와 크레딧을 조회합니다."),
        privacy=tr(
            "로그인과 인증 갱신은 공식 CLI가 담당합니다. UsageDesk는 ChatGPT 비밀번호나 토큰을 읽거나 저장하지 않고 CLI 경로와 연결 여부만 암호화해 저장합니다."
        ),
        placeholder=tr("Codex CLI 실행 파일 · codex.exe 또는 codex.cmd"),
        choose=tr("Codex CLI 선택"),
        open_login=tr("Codex CLI 로그인 열기"),
        ready=tr("이미 Codex CLI에 로그인했다면 현재 CLI 계정을 연결하세요."),
    ),
    "claude": SimpleNamespace(
        module=claude_cli,
        login=("auth", "login"),
        missing="CLAUDE_NOT_FOUND",
        failed="CLAUDE_COMMAND_FAILED",
        filter="Claude Code (*.exe *.cmd)",
        title=tr("Claude 사용량 연결"),
        intro=tr(
            "공식 Claude Code의 /usage 결과로 5시간·7일 한도를 조회합니다. 터미널용과 데스크톱 앱에 포함된 Claude Code를 모두 쓸 수 있으며, 조회할 때 모델을 호출하지 않습니다."
        ),
        privacy=tr(
            "로그인과 인증 갱신은 Claude Code가 담당합니다. UsageDesk는 Claude 비밀번호나 토큰을 읽거나 저장하지 않고 실행 파일 경로와 연결 여부만 암호화해 저장합니다."
        ),
        placeholder=tr("Claude Code 실행 파일 · claude.exe 또는 claude.cmd"),
        choose=tr("Claude Code 선택"),
        open_login=tr("Claude Code 로그인 열기"),
        ready=tr("이미 Claude Code에 로그인했다면 현재 계정을 연결하세요."),
    ),
    "grok": SimpleNamespace(
        module=grok_cli,
        login=("login",),
        missing="GROK_NOT_FOUND",
        failed="GROK_COMMAND_FAILED",
        filter="Grok CLI (*.exe)",
        title=tr("Grok 계정 연결"),
        intro=tr(
            "공식 Grok CLI의 에이전트 모드로 계정 한도를 조회합니다. 이 조회 항목은 xAI 사용 안내서에 없어 CLI 업데이트로 바뀔 수 있습니다."
        ),
        privacy=tr(
            "로그인과 인증 갱신은 공식 CLI가 담당합니다. UsageDesk는 Grok 비밀번호나 토큰을 읽거나 저장하지 않고 CLI 경로와 연결 여부만 암호화해 저장합니다."
        ),
        placeholder=tr("Grok CLI 실행 파일 · grok.exe"),
        choose=tr("Grok CLI 선택"),
        open_login=tr("Grok CLI 로그인 열기"),
        ready=tr("이미 Grok CLI에 로그인했다면 현재 CLI 계정을 연결하세요."),
    ),
}


class CliLoginDialog(QDialog):
    def __init__(self, key, parent=None, path=None):
        super().__init__(parent)
        self.cli = CLI_LINKS[key]
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.setWindowTitle(self.cli.title)
        self.resize(580, 320)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        self.heading = label()
        self.heading.setStyleSheet("font-size:16px;font-weight:600")
        layout.addWidget(self.heading)
        self.status = label()
        layout.addWidget(self.status)
        self.path = QLineEdit()
        self.path.setPlaceholderText(self.cli.placeholder)
        self.choose = QPushButton(self.cli.choose)
        self.choose.clicked.connect(self.choose_cli)
        self.retry = QPushButton(tr("다시 찾기"))
        self.retry.clicked.connect(self.detect)
        self.install = QPushButton(tr("공식 CLI 설치 안내 열기"))
        self.install.clicked.connect(self.open_install)
        self.login_button = QPushButton(self.cli.open_login)
        self.login_button.clicked.connect(self.start_login)
        actions = QHBoxLayout()
        for control in (self.login_button, self.install, self.retry):
            actions.addWidget(control)
        layout.addLayout(actions)
        self.advanced = QPushButton(tr("실행 파일 위치 확인 및 변경"))
        self.advanced.setCheckable(True)
        self.advanced.toggled.connect(self.path.setVisible)
        self.advanced.toggled.connect(self.choose.setVisible)
        layout.addWidget(self.advanced)
        layout.addWidget(self.path)
        layout.addWidget(self.choose)
        self.path.hide()
        self.choose.hide()
        layout.addWidget(label(self.cli.intro))
        privacy = label(self.cli.privacy)
        privacy.setProperty("muted", True)
        layout.addWidget(privacy)
        self.cli_path = None
        self.process = None
        self.wait_login = QTimer(self, interval=500)
        self.wait_login.timeout.connect(self.login_progress)
        self.awaiting_install = False
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.connect_button = buttons.button(QDialogButtonBox.Ok)
        self.connect_button.setText(tr("현재 CLI 계정 연결"))
        self.connect_button.setProperty("variant", "primary")
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for control in (self.install, self.retry, self.login_button, self.advanced, self.choose):
            control.setAutoDefault(False)
        self.path.textChanged.connect(self.sync_path)
        try:
            saved = self.cli.module.validate_cli(path)
        except ProviderError:
            self.detect()
        else:
            self.path.setText(str(saved))

    def detect(self):
        detected = str(self.cli.module.find_cli() or "")
        if detected == self.path.text():
            self.sync_path()
        else:
            self.path.setText(detected)

    def sync_path(self):
        try:
            target = self.cli.module.validate_cli(self.path.text())
        except ProviderError:
            target = None
        ready = target is not None
        self.install.setVisible(not ready)
        self.login_button.setVisible(ready)
        self.connect_button.setEnabled(ready and not self.wait_login.isActive())
        self.connect_button.setDefault(ready)
        self.retry.setDefault(not ready)
        if ready and not self.advanced.isChecked():
            self.connect_button.setFocus()
        self.connect_button.setVisible(ready)
        if ready:
            self.heading.setText(tr("실행 파일을 찾았습니다 · {p0}", p0=target.name))
            self.status.setText(self.cli.ready)
        else:
            self.heading.setText(tr("연결할 실행 파일을 찾지 못했습니다"))
            self.status.setText(
                tr("Codex 앱이 설치돼 있다면 한 번 실행한 뒤 ‘다시 찾기’를 누르세요. 그래도 찾지 못하면 공식 CLI를 설치하거나 실행 파일을 직접 선택하세요.")
                if self.cli.module is codex_cli else
                tr("설치 후 ‘다시 찾기’를 누르거나 실행 파일을 직접 선택하세요."))
        self.path.setToolTip(str(target or ""))

    def login_progress(self):
        result = self.process.poll()
        if result is None:
            return
        self.wait_login.stop()
        self.sync_path()
        if result == 0:
            self.status.setText(tr("로그인을 마쳤다면 ‘현재 CLI 계정 연결’을 누르세요."))
        else:
            self.status.setText(tr("로그인이 완료되지 않았습니다. 로그인 창을 다시 열어 주세요."))

    def choose_cli(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.cli.choose, self.path.text(), self.cli.filter
        )
        if path:
            self.path.setText(path)

    def open_install(self):
        self.awaiting_install = QDesktopServices.openUrl(QUrl(self.cli.module.INSTALL_URL))
        if not self.awaiting_install:
            self.status.setText(tr("브라우저를 열 수 없습니다. 기본 브라우저 설정을 확인하세요."))

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == event.Type.ActivationChange and self.isActiveWindow()
                and getattr(self, 'awaiting_install', False)):
            self.awaiting_install = False
            if not self.path.text():
                self.detect()

    def start_login(self):
        if self.process is not None and self.process.poll() is None:
            self.status.setText(tr("열린 CLI 창에서 로그인을 완료한 뒤 연결하세요."))
            return
        try:
            path = self.cli.module.validate_cli(self.path.text())
            self.process = subprocess.Popen(
                [str(path), *self.cli.login], cwd=getattr(self, 'profile_dir', str(path.parent)),
                **({'env': self.profile_env} if hasattr(self, 'profile_env') else {}),
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
            if self.cli.module is codex_cli:
                self.connect_button.setEnabled(False)
                self.wait_login.start()
            self.status.setText(tr("CLI 창에서 로그인 완료 후 ‘현재 CLI 계정 연결’을 누르세요."))
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])
        except OSError:
            self.status.setText(MESSAGES[self.cli.failed])

    def accept(self):
        if self.wait_login.isActive():
            return
        try:
            self.cli_path = self.cli.module.validate_cli(self.path.text())
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])
            return
        super().accept()


class UsagePane(QWidget):
    profile_task = Task
    profile_dialog = CliLoginDialog
    messages = MESSAGES

    changed = Signal()
    toggle_quota_display_requested = Signal()
    open_diagnostics_requested = Signal()
    graph_style_toggled = Signal(str, bool)

    def __init__(self, directory, parent=None, autoload=True, prefs: AppPreferences | None = None):
        super().__init__(parent)
        self.directory = directory
        self.prefs: AppPreferences = prefs or AppPreferences()
        self.usage = create_usage_service(directory)
        self.sessions = self.usage.sessions
        self.policies = self.usage.policies
        self.smart_policy = self.usage.smart_policy
        self.reset_schedules = self.usage.reset_schedules
        self.notifications = self.usage.notifications
        self.snapshots = self.usage.snapshots
        self.errors = self.usage.errors
        self.announcement_service = CodexAnnouncementService()
        self.codex_announcement: CodexResetAnnouncement | None = None
        self._announcement_pending = False
        self.debug_config = DebugSimulationConfig()
        self._saved_live_snapshots: dict | None = None

        self.tasks = {}
        self._refresh_feedback_until = 0.0
        self.closed = False
        self.cards = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.profiles = Profiles(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 20)
        layout.setSpacing(12)
        intro = label(
            tr(
                "처음 연결하려면 서비스 이름이나 ‘연결하기’를 누르세요. 연결한 서비스는 이름을 누르면 상세 한도가 열립니다."
            )
        )
        intro.setProperty("muted", True)
        header = QHBoxLayout()
        header.addWidget(intro, 1)
        self.manage = QPushButton(local('계정 관리 · 추가', 'Manage accounts'))
        self.manage.clicked.connect(self.manage_accounts)
        header.addWidget(self.manage)
        analytics = QPushButton(local('사용량 분석','Analytics'))
        analytics.clicked.connect(self.analytics)
        header.addWidget(analytics)
        layout.addLayout(header)

        # Quick view toolbar card (1-click used/remaining toggle + ring/pace toggle + weekdays-only)
        from PySide6.QtWidgets import QFrame

        quick_card = QFrame()
        quick_card.setProperty("card", True)
        quick = QHBoxLayout(quick_card)
        quick.setContentsMargins(14, 10, 14, 10)
        quick.setSpacing(8)
        self.quota_toggle_btn = QPushButton(tr("사용량 / 잔량 전환"))
        self.quota_toggle_btn.clicked.connect(self.toggle_quota_display_requested.emit)
        self.graph_toggle_btn = QPushButton(tr("페이스 그래프 보기"))
        self.graph_toggle_btn.clicked.connect(self._toggle_graph_style)
        self.weekdays_check = QCheckBox(tr("평일 전용"))
        self.weekdays_check.setChecked(self.prefs.pace_weekdays_only)
        self.weekdays_check.toggled.connect(self._toggle_weekdays)
        self.mode_badge = QLabel("")
        self.mode_badge.setProperty("muted", True)
        quick.addWidget(self.quota_toggle_btn)
        quick.addWidget(self.graph_toggle_btn)
        quick.addWidget(self.weekdays_check)
        quick.addStretch()
        quick.addWidget(self.mode_badge)
        layout.addWidget(quick_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("pageScrollContent")
        cards_layout = QVBoxLayout(content)
        cards_layout.setContentsMargins(0, 2, 8, 8)
        cards_layout.setSpacing(14)
        self.notice = self._removed_logins_notice()
        if self.notice is not None:
            cards_layout.addWidget(self.notice)
        from .account_overview import AccountOverview
        self.overview = AccountOverview(self)
        cards_layout.addWidget(self.overview)
        self.details = QHBoxLayout()
        self.details.addWidget(self.overview.graph, 4)
        cards_layout.addLayout(self.details)
        names = {
            "claude": tr("Claude · Claude Code 계정"),
            "codex": tr("Codex · CLI 계정"),
            "antigravity": tr("Antigravity · Google 계정"),
            "grok": tr("Grok · CLI 계정"),
        }
        for key, name in names.items():
            card = QGroupBox(name)
            card_layout = QVBoxLayout(card)

            status = label(tr("계정 미연결"))
            card_layout.addWidget(status)
            data = QWidget()
            data_layout = UsageRows(data, key, self.toggle_quota_display_requested.emit)
            data_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.addWidget(data)
            row = QHBoxLayout()
            buttons = []
            # QPushButton.clicked emits a bool; keep it separate from the captured provider key.
            for text, callback in (
                (tr("연결 / 다시 연결"), lambda checked=False, k=key: self.login(k)),
                (tr("새로고침"), lambda checked=False, k=key: self.refresh(k, True)),
                (tr("연결 해제"), lambda checked=False, k=key: self.request_disconnect(k)),
            ):
                button = QPushButton(text)
                button.clicked.connect(callback)
                row.addWidget(button)
                buttons.append(button)
            diag_btn = QPushButton(tr("연결 진단"))
            diag_btn.setVisible(False)
            diag_btn.clicked.connect(self.open_diagnostics_requested.emit)
            row.addWidget(diag_btn)
            buttons.append(diag_btn)
            card_layout.addLayout(row)
            self.cards[key] = (status, data_layout, buttons)
            self.overview.cards[key] = card
            self.details.addWidget(card, 6)
        cards_layout.addWidget(self._official_pages())
        cards_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        layout.addWidget(
            label(
                tr(
                    "로그인은 각 서비스의 공식 프로그램이 관리합니다. UsageDesk는 비밀번호·토큰·쿠키를 읽거나 저장하지 않고 연결 설정만 저장합니다."
                )
            )
        )
        self.wake_timer = QTimer(self)
        self.wake_timer.setSingleShot(True)
        self.wake_timer.timeout.connect(self.refresh_on_wake)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        if autoload:
            for key in self.sessions:
                self.restore(key)
        self._sync_quick_controls()
        self.render()

    def analytics(self):
        from .analytics import Analysis
        dialog = Analysis(self)
        dialog.exec()
        dialog.deleteLater()

    def manage_accounts(self):
        from .profile_ui import AccountDialog
        dialog = AccountDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def _official_pages(self):
        """Services without an official way to read usage only get a link."""
        box = QGroupBox(tr("Cursor는 공식 페이지에서 확인"))
        layout = QVBoxLayout(box)
        layout.addWidget(
            label(tr("외부 앱이 사용량을 읽는 공식 방법을 찾지 못해 자동으로 조회하지 않습니다."))
        )
        button = QPushButton(tr("Cursor 사용량 열기"))
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(CURSOR_USAGE_URL)))
        layout.addWidget(button, 0, Qt.AlignLeft)
        return box

    def _removed_logins_notice(self):
        removed = self.usage.removed_logins
        if not removed:
            return None
        names = {"claude": "Claude", "codex": "Codex", "grok": "Grok", "grokbot": "Grok Bot"}
        box = QGroupBox(tr("저장된 로그인을 삭제했습니다"))
        layout = QVBoxLayout(box)
        layout.addWidget(
            label(
                tr(
                    "이전 버전이 저장한 연결 정보({p0})를 이 PC에서 지웠습니다. 이제 공식 프로그램이 제공하는 값만 읽습니다.\n"
                    "필요한 서비스는 아래에서 다시 연결하세요. 서비스 쪽에 남은 로그인 세션은 각 계정 설정에서 확인하세요.",
                    p0=" · ".join(names[key] for key in removed if key in names),
                )
            )
        )
        button = QPushButton(tr("확인했습니다"))
        button.clicked.connect(self._dismiss_notice)
        layout.addWidget(button, 0, Qt.AlignLeft)
        return box

    def _dismiss_notice(self):
        try:
            dismiss_notice(self.directory)
        except OSError:
            AppLog.error("Auth", "Could not clear the sign-in removal notice")
        self.notice.hide()

    def set_preferences(self, prefs: AppPreferences) -> None:
        previous_mode = self.prefs.refresh_mode
        previous_interval = self.prefs.fixed_interval
        self.prefs = prefs.sanitized()
        if (
            self.prefs.refresh_mode != previous_mode
            or self.prefs.fixed_interval != previous_interval
        ):
            # Changing mode/interval only reschedules timers; never bursts requests immediately.
            interval = self.usage.reschedule(self.prefs, time.monotonic())
            AppLog.event(
                "Refresh",
                f"Refresh cadence updated: mode={self.prefs.refresh_mode}, interval={interval}s",
            )
        if not self.prefs.codex_announcement_enabled:
            self.codex_announcement = None
        self._sync_quick_controls()
        self.render()

    def _effective_interval(self) -> int:
        return self.usage.interval(self.prefs)

    def _sync_quick_controls(self) -> None:
        is_pace = self.prefs.graph_style == "pace"
        self.graph_toggle_btn.setText(
            tr("표준 막대 보기") if is_pace else tr("페이스 그래프 보기")
        )
        self.weekdays_check.blockSignals(True)
        self.weekdays_check.setChecked(self.prefs.pace_weekdays_only)
        self.weekdays_check.setVisible(is_pace)
        self.weekdays_check.blockSignals(False)
        interval = self._effective_interval()
        mode_text = (
            tr("스마트 · {p0}분", p0=interval // 60)
            if self.prefs.refresh_mode == "smart"
            else tr("고정 · {p0}분", p0=interval // 60)
        )
        self.mode_badge.setText(mode_text)

    def _toggle_graph_style(self) -> None:
        new_style = "ring" if self.prefs.graph_style == "pace" else "pace"
        self.graph_style_toggled.emit(new_style, self.prefs.pace_weekdays_only)

    def _toggle_weekdays(self, checked: bool) -> None:
        self.graph_style_toggled.emit(self.prefs.graph_style, bool(checked))

    def is_visually_refreshing(self) -> bool:
        return bool(self.tasks) or time.monotonic() < self._refresh_feedback_until

    def apply_debug_simulation(self, config: DebugSimulationConfig) -> None:
        self.debug_config = config
        if config.enabled:
            if self._saved_live_snapshots is None:
                self._saved_live_snapshots = dict(self.snapshots)
            sim = build_debug_snapshots(config)
            for key, snap in sim.items():
                prev = self.snapshots.get(key)
                self.snapshots[key] = snap
                self.notifications.check_snapshot(
                    key, PROVIDER_NAMES.get(key, key), "debug", snap, prev
                )
            if config.simulate_codex_announcement:
                self.codex_announcement = CodexResetAnnouncement(
                    title="Codex Global Reset Watch (Debug)",
                    expected_at_utc=datetime.now(UTC),
                    quote="Simulated global quota reset announcement for UI verification.",
                )
            else:
                self.codex_announcement = None
        else:
            if self._saved_live_snapshots is not None:
                self.snapshots.clear()
                self.snapshots.update(self._saved_live_snapshots)
                self._saved_live_snapshots = None
            self.codex_announcement = None
        self.render()

    def submit(self, key, kind, operation):
        if key in self.tasks or self.closed:
            return
        task = Task(key, self.sessions[key].epoch, kind, operation)
        self.tasks[key] = task
        task.signals.done.connect(self.completed)
        self.pool.start(task)
        self.render()

    def restore(self, key):
        self.submit(key, "restore", self.usage.restore(key))

    def login(self, key):
        if key in self.tasks or self.usage.login_blocked(key, time.monotonic()):
            return
        session = self.sessions[key]
        dialog = CliLoginDialog(key, self, session.cli_path)
        if self.errors.get(key) == "AUTH_REQUIRED" and dialog.connect_button.isEnabled():
            dialog.status.setText(MESSAGES["AUTH_REQUIRED"])
        accepted = dialog.exec() == QDialog.Accepted
        path = dialog.cli_path
        dialog.deleteLater()
        if accepted:
            self.submit(key, "fetch", self.usage.connect(key, time.monotonic(), path))

    def request_disconnect(self,key):
        from .profile_ui import detach_history
        if detach_history(self,key):
            self.disconnect(key)

    def disconnect(self, key):
        self.usage.disconnect(key)
        self.render()

    def refresh(self, key, manual=False, *, bypass_backoff: bool | None = None):
        if any(a.original and a.uid == key and not a.enabled for a in self.profiles.rows):
            return
        if key == "antigravity" and self.wake_timer.isActive() and (not manual or bypass_backoff is False):
            return
        if self.debug_config.enabled:
            return
        if self.closed or key in self.tasks:
            return
        now = time.monotonic()
        operation = self.usage.begin(key, self.prefs, now, manual, bypass_backoff=bypass_backoff)
        if operation is None:
            return
        if manual:
            self._refresh_feedback_until = max(
                self._refresh_feedback_until, now + MIN_REFRESH_FEEDBACK_SECONDS
            )
        self.submit(key, "fetch", operation)

    def refresh_all(self, manual: bool = True):
        self.profiles.poll(manual)
        for key in self.sessions:
            self.refresh(key, manual)

    def refresh_on_window_open(self) -> None:
        """Promote smart mode to active and refresh (bypassing backoff) with 10s debounce."""
        if self.closed or self.debug_config.enabled:
            return
        self._maybe_fetch_codex_announcement()
        refresh = self.usage.window_opened(self.prefs, time.monotonic())
        self._sync_quick_controls()
        if not refresh:
            return
        for key in self.sessions:
            self.refresh(key, manual=True, bypass_backoff=key != "antigravity")

    def schedule_wake_refresh(self):
        """Coalesce both Windows resume messages while the network reconnects."""
        if not self.closed and not self.debug_config.enabled:
            self.wake_timer.start(10_000)

    def refresh_on_wake(self) -> None:
        """Refresh once after resume, respecting per-service failure backoff."""
        if self.closed or self.debug_config.enabled:
            return
        AppLog.event("Refresh", "System resumed from sleep; triggering usage refresh")
        for key in self.usage.wake_targets():
            self.refresh(key, manual=True, bypass_backoff=False)

    def _maybe_fetch_codex_announcement(self) -> None:
        if (
            not self.prefs.codex_announcement_enabled
            or self.sessions["codex"].tokens is None
            or self._announcement_pending
            or self.debug_config.enabled
        ):
            return
        self._announcement_pending = True

        def _work():
            return self.announcement_service.fetch_if_needed()

        task = Task("_codex_announcement", 0, "announcement", _work)
        task.signals.done.connect(self._announcement_done)
        self.pool.start(task)

    @Slot(object)
    def _announcement_done(self, result) -> None:
        self._announcement_pending = False
        _task, value, _error = result
        if not self.closed and self.prefs.codex_announcement_enabled:
            if value != self.codex_announcement:
                self.codex_announcement = value
                self.render()

    def tick(self):
        if self.closed or self.debug_config.enabled:
            return
        self.profiles.poll()
        now = time.monotonic()
        if (not self.tasks and not self.snapshots and not self.errors
                and not any(s.tokens is not None for s in self.sessions.values())
                and not self._refresh_feedback_until):
            return
        if now >= self._refresh_feedback_until:
            self._refresh_feedback_until = 0.0
        for key, verify in self.usage.tick(now):
            if verify:
                self.refresh(key, manual=True, bypass_backoff=False)
            else:
                self.refresh(key)
        self.render()

    @Slot(object)
    def completed(self, result):
        task, value, error = result
        if self.tasks.get(task.key) is task:
            self.tasks.pop(task.key)
        if task.kind == 'profile':
            if not self.closed:
                self.profiles.complete(task, value, error)
            return
        if self.closed or task.epoch != self.sessions[task.key].epoch:
            return
        key = task.key
        if task.kind == "restore":
            if self.usage.restored(key, task.epoch, value, error):
                self.refresh(key)
        elif self.usage.finish(
            key, task.epoch, value, error, self.prefs, time.monotonic(), datetime.now(UTC)
        ) and key == "codex":
            self._maybe_fetch_codex_announcement()
        self.profiles.deduplicate(key)
        if not error and self.snapshots.get(key) is value and value is not None:
            self.profiles.observe(next(a for a in self.profiles.rows if a.uid == key), value)
        self._sync_quick_controls()
        self.render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'details'):
            self.details.setDirection(QHBoxLayout.LeftToRight if self.width() >= 920 else QHBoxLayout.TopToBottom)

    def _quota_display_mode(self) -> str:
        owner = self.parent()
        while owner is not None and not hasattr(owner, "bar"):
            owner = owner.parent()
        if owner is not None and hasattr(owner, "bar"):
            return owner.bar.options.quota_display
        return "used"

    def render(self):
        now = datetime.now(UTC)
        now_mono = time.monotonic()
        show_remaining = self._quota_display_mode() == "remaining"
        time_format = self.prefs.time_format
        use_pace = self.prefs.graph_style == "pace"

        for key, (status, layout, buttons) in self.cards.items():
            policy = self.policies[key]
            snapshot = self.snapshots.get(key)
            error = self.errors.get(key)
            text = MESSAGES.get(
                error, tr("계정 미연결") if self.sessions[key].tokens is None else tr("연결됨")
            )
            if error == "USAGE_UNAVAILABLE":
                text = tr("인증 연결됨 · 서비스가 현재 사용률을 제공하지 않습니다.")
            if key in self.tasks:
                text = tr("인증·사용량 확인 중…")
            if policy.retry_at > now_mono and not policy.halted:
                text += tr(" · 재시도까지 {p0}초", p0=int(policy.retry_at - now_mono) + 1)
            elif error == "USAGE_UNAVAILABLE" and policy.next_auto > now_mono:
                minutes = max(1, int((policy.next_auto - now_mono + 59) // 60))
                text += tr(" · 다음 자동 조회 약 {p0}분 후", p0=minutes)
            if snapshot:
                age = (now - snapshot.fetched_at).total_seconds()
                stale = bool(error) or age > max(360, self._effective_interval() * 2)
                prefix = (
                    tr("마지막 인증·기간 조회")
                    if snapshot.limits and all(q.used_percent is None for q in snapshot.limits)
                    else tr("이전 데이터")
                    if stale
                    else tr("마지막 성공 조회")
                )
                text += f"\n{prefix} · {snapshot.fetched_at.astimezone():%m-%d %H:%M:%S}"
            if key == "codex" and self.codex_announcement is not None:
                ann = self.codex_announcement
                when = (
                    f" ({format_clock_time(ann.expected_at_utc, time_format)})"
                    if ann.expected_at_utc is not None
                    else ""
                )
                text += "\n" + tr(
                    "공식 리셋 예고 (Beta · {p0}): {p1}{p2}",
                    p0=ann.source,
                    p1=ann.title,
                    p2=when,
                )

            status.setText(text)
            buttons[0].setEnabled(
                key not in self.tasks
                and (error != "RATE_LIMITED" or now_mono >= policy.retry_at)
            )
            # Manual refresh bypasses failure backoff while respecting auth halt & 10s cooldown.
            buttons[1].setEnabled(
                self.sessions[key].tokens is not None
                and not policy.halted
                and key not in self.tasks
                and now_mono - policy.last_start >= 10
            )
            if len(buttons) > 3:
                buttons[3].setVisible(bool(error and error in AUTH_ACTION_ERRORS))

            layout.sync(snapshot, now, show_remaining, use_pace,
                        self.prefs.pace_weekdays_only, time_format)
        self.overview.refresh()
        self.changed.emit()

    def shutdown(self):
        self.closed = True
        self.wake_timer.stop()
        for cancel in self.profiles.cancel.values():
            cancel.set()
        self.timer.stop()
        for session in self.sessions.values():
            session.reset()
        self.pool.clear()
