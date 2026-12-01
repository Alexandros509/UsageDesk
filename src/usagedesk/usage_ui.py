from __future__ import annotations

import random
import subprocess
import time
from datetime import UTC, datetime

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .antigravity import INSTALL_URL, AntigravitySession, find_cli, validate_cli
from .applog import AppLog
from .credentials import CredentialVault
from .domain import (
    MAX_JITTER_FRACTION,
    RefreshPolicy,
    ResetVerificationSchedule,
    SmartRefreshPolicy,
)
from .formatting import (
    PROVIDER_NAMES,
    exhausted_weekly,
    format_clock_time,
    limit_color_hex,
)
from .grok import GROK_CLI, GrokSession
from .grokbot import DASHBOARD_URL, GrokBotSession, session_cookie
from .i18n import tr
from .notifications import NotificationCoordinator
from .oauth import CONFIGS, MANUAL_REDIRECT, LoopbackLogin, ProviderError, Transaction
from .pace import PaceGraphWidget, build_pace_points
from .preferences import (
    AppPreferences,
    CodexAnnouncementService,
    CodexResetAnnouncement,
    DebugSimulationConfig,
    build_debug_snapshots,
)
from .providers import AccountSession

MESSAGES = {
    "AGY_NOT_FOUND": tr("Antigravity CLI를 찾지 못했습니다. agy.exe 설치 경로를 선택하세요."),
    "AGY_COMMAND_FAILED": tr(
        "Antigravity CLI 조회에 실패했습니다. CLI에서 로그인과 /usage 동작을 확인하세요."
    ),
    "INVALID_SESSION": tr("웹 세션 형식이 올바르지 않습니다. 세션 쿠키 값 하나만 입력하세요."),
    "LOCAL_AUTH_MISSING": tr(
        "로컬 Cursor 로그인을 찾지 못했습니다. 같은 계정으로 Cursor에 로그인하거나 웹 세션으로 연결하세요."
    ),
    "AUTH_BUSY": tr("Grok CLI가 인증을 갱신 중입니다. 잠시 후 자동 재시도합니다."),
    "AUTH_REQUIRED": tr("인증이 만료되었습니다. 다시 로그인하세요."),
    "AUTH_DENIED": tr("로그인 승인이 취소되었습니다."),
    "AUTH_EXPIRED": tr("로그인 시간이 만료되었습니다. 다시 시작하세요."),
    "INVALID_CALLBACK": tr(
        "콜백 주소·state가 일치하지 않습니다. 이번 로그인에서 받은 값을 붙여 넣으세요."
    ),
    "PORT_BUSY": tr("로그인 포트를 사용 중입니다. 다른 로그인 창을 닫고 다시 시도하세요."),
    "RATE_LIMITED": tr("요청 제한 · 서버 대기 시간 후 재시도합니다."),
    "CLOUDFLARE_BLOCKED": tr(
        "Cloudflare 보안 검사에 차단되었습니다. 브라우저에서 서비스 페이지를 열어 확인한 뒤 잠시 후 다시 시도하세요."
    ),
    "USAGE_DASHBOARD_UNAVAILABLE": tr(
        "계정 요금제에서 사용량 대시보드를 제공하지 않습니다. 무료 요금제이거나 Team/Enterprise 관리자 설정을 확인하세요."
    ),
    "OFFLINE": tr("네트워크 연결을 확인하세요."),
    "TIMEOUT": tr("응답 시간이 초과되었습니다."),
    "SERVER_ERROR": tr("서비스 오류 · 잠시 후 재시도합니다."),
    "BLOCKED": tr("서비스에서 요청을 차단했습니다. 브라우저에서 계정을 확인한 후 다시 연결하세요."),
    "PARSE_ERROR": tr("응답 형식이 예상과 다릅니다. 마지막 성공 데이터를 유지합니다."),
    "UNSUPPORTED": tr("계정에서 표시할 사용량 데이터를 제공하지 않았습니다."),
    "USAGE_UNAVAILABLE": tr(
        "Grok 응답에 현재 사용량 값이 없습니다. 이전 값은 마지막 성공 조회 기준입니다. 새로고침으로 다시 확인할 수 있습니다."
    ),
    "REQUEST_REJECTED": tr("서비스가 요청을 거절했습니다. 인증 방식·계정 권한 확인이 필요합니다."),
    "STORAGE_ERROR": tr(
        "자격 증명 암호화·읽기·삭제에 실패했습니다. 다시 연결하세요. 삭제 실패 시 저장 파일이 남을 수 있습니다."
    ),
    "INTERNAL_ERROR": tr("처리에 실패했습니다. 다시 시도하세요."),
}

AUTH_ACTION_ERRORS = frozenset({
    "AUTH_REQUIRED",
    "BLOCKED",
    "USAGE_DASHBOARD_UNAVAILABLE",
    "LOCAL_AUTH_MISSING",
    "INVALID_SESSION",
    "AGY_NOT_FOUND",
    "REQUEST_REJECTED",
    "STORAGE_ERROR",
})
MIN_REFRESH_FEEDBACK_SECONDS = 0.8


def label(text=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


class ClickableLabel(QLabel):
    clicked = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class LoginDialog(QDialog):
    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.config = CONFIGS[key]
        self.transaction = None
        self.listener = None
        self.code = None
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.setWindowTitle(tr("{p0} 로그인", p0=self.config.label))
        self.resize(610, 290)
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                tr(
                    "기본 브라우저에서 직접 로그인합니다. 비밀번호는 앱에 입력하지 않습니다.\n"
                    "원본 공개 클라이언트를 참고한 실험적 연동입니다. 승인 화면의 앱과 권한을 확인하세요."
                )
            )
        )
        self.status = label(tr("브라우저 로그인을 시작하세요. 로그인은 5분 후 만료됩니다."))
        layout.addWidget(self.status)
        self.start_button = QPushButton(tr("브라우저 로그인 시작"))
        self.start_button.clicked.connect(lambda: self.start(False))
        layout.addWidget(self.start_button)
        if key == "claude":
            manual = QPushButton(tr("Claude 대체 로그인 · 인증 코드 붙여 넣기"))
            manual.clicked.connect(lambda: self.start(True))
            layout.addWidget(manual)
        self.callback = QLineEdit()
        self.callback.setEchoMode(QLineEdit.Password)
        self.callback.setPlaceholderText(
            tr("자동 연결 실패 시 전체 콜백 URL · 대체 로그인에서는 code#state")
        )
        self.callback.setMaxLength(8192)
        layout.addWidget(self.callback)
        submit = QPushButton(tr("붙여 넣은 값 확인"))
        submit.clicked.connect(self.submit_callback)
        layout.addWidget(submit)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_callback)
        self.timer.start(200)
        self.finished.connect(self.cleanup)

    def start(self, manual=False):
        if self.listener:
            self.listener.close()
            self.listener = None
        if self.transaction:
            self.transaction.consumed = True
        self.callback.clear()
        try:
            if manual:
                self.transaction = Transaction(self.config, MANUAL_REDIRECT)
            else:
                self.listener = LoopbackLogin(self.config)
                self.transaction = self.listener.transaction
            if not QDesktopServices.openUrl(QUrl(self.transaction.authorize_url())):
                raise ProviderError("INTERNAL_ERROR")
            self.status.setText(
                tr("브라우저에서 승인한 후 돌아오세요. 자동 연결을 기다리는 중입니다.")
                if not manual
                else tr("브라우저에 표시된 code#state 또는 전체 콜백 URL을 아래에 붙여 넣으세요.")
            )
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])

    def submit_callback(self):
        if not self.transaction:
            return
        raw = self.callback.text().strip()
        self.callback.clear()
        try:
            self.code = self.transaction.accept(raw)
            self.accept()
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])

    def check_callback(self):
        if self.listener and self.listener.code:
            self.code = self.listener.code
            self.accept()
        elif self.listener and self.listener.error:
            self.status.setText(MESSAGES.get(self.listener.error, tr("로그인 실패")))
        elif self.transaction and self.transaction.expired:
            self.status.setText(MESSAGES["AUTH_EXPIRED"])
            if self.listener:
                self.listener.close()

    def cleanup(self, *_):
        self.timer.stop()
        self.callback.clear()
        if self.listener:
            self.listener.close()
        elif self.transaction:
            self.transaction.consumed = True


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
        self.operation = None  # Drop closures holding authentication codes/verifiers.
        self.signals.done.emit((self, result, error))


class GrokLoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.setWindowTitle(tr("Grok CLI 계정 연결"))
        self.resize(580, 240)
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                tr(
                    "설치된 Grok CLI의 현재 개인 계정으로 실제 사용 한도를 조회합니다.\n"
                    "인증 토큰은 공식 Grok 인증·한도 조회 서비스에 전송합니다.\n"
                    "자동 갱신 시 CLI 인증 파일을 안전하게 갱신하며, 연결 해제는 CLI 로그인을 유지합니다."
                )
            )
        )
        layout.addWidget(label(str(GROK_CLI)))
        self.status = label(tr("이미 로그인했다면 ‘현재 CLI 계정 연결’을 누르세요."))
        layout.addWidget(self.status)
        self.start_button = QPushButton(tr("Grok CLI 로그인 열기"))
        self.start_button.clicked.connect(self.start_login)
        layout.addWidget(self.start_button)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("현재 CLI 계정 연결"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.process = None

    def start_login(self):
        if self.process is not None and self.process.poll() is None:
            self.status.setText(tr("열린 CLI 창에서 로그인을 완료한 뒤 연결하세요."))
            return
        try:
            self.process = subprocess.Popen(
                [str(GROK_CLI), "login", "--oauth"],
                cwd=str(GROK_CLI.parent),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            self.status.setText(tr("CLI 창에서 로그인 완료 후 ‘현재 CLI 계정 연결’을 누르세요."))
        except OSError:
            self.status.setText(tr("Grok CLI를 실행할 수 없습니다. 위 설치 경로를 확인하세요."))


class AntigravityLoginDialog(QDialog):
    def __init__(self, parent=None, path=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.setWindowTitle(tr("Antigravity 계정 연결"))
        self.resize(660, 350)
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                tr(
                    "공식 Antigravity CLI의 /usage 결과로 Gemini·Argon·Neon·Claude/GPT 한도를 조회합니다. 공유 한도는 중복 표시하지 않습니다."
                )
            )
        )
        layout.addWidget(
            label(
                tr(
                    "로그인과 인증 갱신은 공식 CLI가 담당합니다. UsageDesk는 Google 비밀번호·쿠키·OAuth 토큰을 읽거나 저장하지 않고 CLI 경로와 연결 여부만 암호화해 저장합니다."
                )
            )
        )
        self.path = QLineEdit(str(path or find_cli() or ""))
        self.path.setPlaceholderText(tr("Antigravity CLI 실행 파일 · agy.exe"))
        layout.addWidget(self.path)
        choose = QPushButton(tr("agy.exe 선택"))
        choose.clicked.connect(self.choose_cli)
        layout.addWidget(choose)
        install = QPushButton(tr("공식 CLI 설치 안내 열기"))
        install.clicked.connect(self.open_install)
        layout.addWidget(install)
        login = QPushButton(tr("Antigravity CLI 로그인 열기"))
        login.clicked.connect(self.start_login)
        layout.addWidget(login)
        self.status = label(
            tr("이미 Antigravity에 로그인했다면 현재 CLI 계정을 연결하세요. /usage 조회 결과만 읽습니다.")
        )
        layout.addWidget(self.status)
        self.cli_path = None
        self.process = None
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("현재 CLI 계정 연결"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_cli(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Antigravity CLI 선택"), self.path.text(), "Antigravity CLI (*.exe)"
        )
        if path:
            self.path.setText(path)

    def open_install(self):
        if not QDesktopServices.openUrl(QUrl(INSTALL_URL)):
            self.status.setText(tr("브라우저를 열 수 없습니다. 기본 브라우저 설정을 확인하세요."))

    def start_login(self):
        if self.process is not None and self.process.poll() is None:
            self.status.setText(tr("열린 CLI 창에서 로그인을 완료한 뒤 연결하세요."))
            return
        try:
            path = validate_cli(self.path.text())
            self.process = subprocess.Popen(
                [str(path)], cwd=str(path.parent), creationflags=subprocess.CREATE_NEW_CONSOLE
            )
            self.status.setText(tr("CLI 창에서 로그인 완료 후 ‘현재 CLI 계정 연결’을 누르세요."))
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])
        except OSError:
            self.status.setText(MESSAGES["AGY_COMMAND_FAILED"])

    def accept(self):
        try:
            self.cli_path = validate_cli(self.path.text())
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])
            return
        super().accept()


class GrokBotLoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.source, self.cookie = None, ""
        self.setWindowTitle(tr("Grok Bot 계정 연결"))
        self.resize(660, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                tr(
                    "Grok Bot에서 사용하는 Cursor 계정의 주간 한도를 연결합니다. 기존 Grok CLI 연결과는 별도입니다."
                )
            )
        )
        self.tabs = QTabWidget()
        local = QWidget()
        local_layout = QVBoxLayout(local)
        local_layout.addWidget(
            label(
                tr(
                    "같은 계정으로 이 PC의 Cursor에 로그인한 경우 사용합니다. 연결 후 조회할 때 로그인 항목 하나만 읽습니다. 원본 로그인·대화·설정은 변경하지 않습니다."
                )
            )
        )
        local_layout.addStretch()
        self.tabs.addTab(local, tr("로컬 Cursor 로그인"))
        web = QWidget()
        web_layout = QVBoxLayout(web)
        web_layout.addWidget(
            label(
                tr(
                    "1. 웹 사용량 페이지를 열어 Grok Bot과 같은 계정으로 로그인하세요.\n"
                    "2. 브라우저 개발자 도구의 Application → Cookies → cursor.com에서 WorkosCursorSessionToken 값만 복사하세요.\n"
                    "3. 아래에 붙여 넣고 연결하세요. 쿠키는 비밀번호처럼 비밀로 관리하고 채팅에 보내지 마세요."
                )
            )
        )
        self.session_input = QLineEdit()
        self.session_input.setEchoMode(QLineEdit.Password)
        self.session_input.setMaxLength(16384)
        self.session_input.setPlaceholderText(tr("세션 쿠키 값 · 입력은 숨겨집니다"))
        web_layout.addWidget(self.session_input)
        web_layout.addWidget(
            label(
                tr(
                    "입력한 세션은 이 Windows 사용자만 복호화할 수 있게 저장합니다. 만료 시 웹에서 새 값을 연결해야 합니다."
                )
            )
        )
        web_layout.addStretch()
        self.tabs.addTab(web, tr("웹 세션"))
        layout.addWidget(self.tabs)
        self.status = label()
        layout.addWidget(self.status)
        self.open_button = QPushButton(tr("웹 사용량 페이지 열기"))
        self.open_button.clicked.connect(self.open_dashboard)
        layout.addWidget(self.open_button)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("선택한 방식으로 연결"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.finished.connect(lambda *_: self.session_input.clear())

    def open_dashboard(self):
        if not QDesktopServices.openUrl(QUrl(DASHBOARD_URL)):
            self.status.setText(tr("브라우저를 열 수 없습니다. 기본 브라우저 설정을 확인하세요."))

    def accept(self):
        source = "cursor" if self.tabs.currentIndex() == 0 else "session"
        try:
            cookie = session_cookie(self.session_input.text()) if source == "session" else ""
        except ProviderError as exc:
            self.status.setText(MESSAGES[exc.code])
            return
        self.source, self.cookie = source, cookie
        self.session_input.clear()
        super().accept()


class UsagePane(QWidget):
    changed = Signal()
    toggle_quota_display_requested = Signal()
    open_diagnostics_requested = Signal()
    graph_style_toggled = Signal(str, bool)

    def __init__(self, directory, parent=None, autoload=True, prefs: AppPreferences | None = None):
        super().__init__(parent)
        self.directory = directory
        self.prefs: AppPreferences = prefs or AppPreferences()
        self.sessions = {key: AccountSession(key, CredentialVault(directory)) for key in CONFIGS}
        self.sessions["grok"] = GrokSession(CredentialVault(directory))
        self.sessions["grokbot"] = GrokBotSession(CredentialVault(directory))
        self.sessions["antigravity"] = AntigravitySession(CredentialVault(directory), directory)
        self.policies = {key: RefreshPolicy() for key in self.sessions}
        self.smart_policy = SmartRefreshPolicy()
        self.reset_schedules = {key: ResetVerificationSchedule() for key in self.sessions}
        self.notifications = NotificationCoordinator(directory)
        self.announcement_service = CodexAnnouncementService()
        self.codex_announcement: CodexResetAnnouncement | None = None
        self._announcement_pending = False
        self.debug_config = DebugSimulationConfig()
        self._saved_live_snapshots: dict | None = None

        self.snapshots = {}
        self.errors = {}
        self.grok_auth_revision = None
        self.grokbot_auth_revision = None
        self.tasks = {}
        self._refresh_feedback_until = 0.0
        self._last_any_fetch_mono = float("-inf")
        self.closed = False
        self.cards = {}
        self.account_bars = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 20)
        layout.setSpacing(12)
        intro = label(
            tr(
                "Claude · Codex · Grok · Grok Bot · Antigravity 사용량 — 실험적 연동\n"
                "각 서비스의 계정 한도를 별도로 표시합니다. Antigravity의 공유 모델 그룹은 한 번만 표시합니다."
            )
        )
        intro.setProperty("muted", True)
        layout.addWidget(intro)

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
        names = {key: config.label for key, config in CONFIGS.items()}
        names["grok"] = tr("Grok · CLI 계정")
        names["grokbot"] = tr("Grok Bot · 웹 계정")
        names["antigravity"] = tr("Antigravity · Google 계정")
        for key, name in names.items():
            card = QGroupBox(name)
            card_layout = QVBoxLayout(card)

            # Multi-account bar for Claude & Codex (hidden when 0 accounts).
            if key in CONFIGS:
                acc_holder = QWidget()
                acc_row = QHBoxLayout(acc_holder)
                acc_row.setContentsMargins(0, 0, 0, 0)
                combo = QComboBox()
                combo.activated.connect(
                    lambda idx, k=key, c=combo: self.switch_account(k, c.itemData(idx))
                )
                add_btn = QPushButton(tr("계정 추가"))
                add_btn.clicked.connect(lambda checked=False, k=key: self.add_account(k))
                rename_btn = QPushButton(tr("별칭"))
                rename_btn.clicked.connect(lambda checked=False, k=key: self.rename_active_account(k))
                remove_btn = QPushButton(tr("계정 삭제"))
                remove_btn.clicked.connect(lambda checked=False, k=key: self.remove_active_account(k))
                acc_row.addWidget(QLabel(tr("계정")))
                acc_row.addWidget(combo, 1)
                acc_row.addWidget(add_btn)
                acc_row.addWidget(rename_btn)
                acc_row.addWidget(remove_btn)
                acc_holder.setVisible(False)
                card_layout.addWidget(acc_holder)
                self.account_bars[key] = (acc_holder, combo, add_btn, rename_btn, remove_btn)

            status = label(tr("계정 미연결"))
            card_layout.addWidget(status)
            data = QWidget()
            data_layout = QVBoxLayout(data)
            data_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.addWidget(data)
            row = QHBoxLayout()
            buttons = []
            # QPushButton.clicked emits a bool; keep it separate from the captured provider key.
            for text, callback in (
                (tr("로그인 / 다시 연결"), lambda checked=False, k=key: self.login(k)),
                (tr("새로고침"), lambda checked=False, k=key: self.refresh(k, True)),
                (tr("연결 해제"), lambda checked=False, k=key: self.disconnect(k)),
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
            cards_layout.addWidget(card)
        cards_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        layout.addWidget(
            label(
                tr(
                    "Claude·Codex·Grok Bot 웹 세션은 Windows 사용자 범위로 암호화됩니다. "
                    "Grok 인증은 CLI와 공유합니다. Antigravity 인증은 공식 CLI가 관리하며, UsageDesk는 연결 설정만 저장합니다."
                )
            )
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        if autoload:
            for key in self.sessions:
                self.restore(key)
        self._sync_quick_controls()
        self.render()

    def set_preferences(self, prefs: AppPreferences) -> None:
        previous_mode = self.prefs.refresh_mode
        previous_interval = self.prefs.fixed_interval
        self.prefs = prefs.sanitized()
        if (
            self.prefs.refresh_mode != previous_mode
            or self.prefs.fixed_interval != previous_interval
        ):
            # Changing mode/interval only reschedules timers; never bursts requests immediately.
            if self.prefs.refresh_mode == "fixed":
                self.smart_policy.reset()
            interval = self._effective_interval()
            now = time.monotonic()
            for policy in self.policies.values():
                policy.reschedule(now, interval)
            AppLog.event(
                "Refresh",
                f"Refresh cadence updated: mode={self.prefs.refresh_mode}, interval={interval}s",
            )
        if not self.prefs.codex_announcement_enabled:
            self.codex_announcement = None
        self._sync_quick_controls()
        self.render()

    def _effective_interval(self) -> int:
        return self.smart_policy.effective_interval(
            self.prefs.refresh_mode, self.prefs.fixed_interval
        )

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
                self.snapshots = dict(self._saved_live_snapshots)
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
        session = self.sessions[key]
        epoch = session.epoch
        self.submit(key, "restore", lambda: session.restore(epoch))

    def login(self, key, *, add_mode: bool = False):
        if key in self.tasks:
            return
        if (
            not add_mode
            and self.errors.get(key) == "RATE_LIMITED"
            and time.monotonic() < self.policies[key].retry_at
        ):
            return
        if key == "antigravity":
            session = self.sessions[key]
            dialog = AntigravityLoginDialog(self, session.cli_path)
            accepted = dialog.exec() == QDialog.Accepted
            path = dialog.cli_path
            dialog.deleteLater()
            if accepted:
                epoch = session.reset()
                self.snapshots.pop(key, None)
                self.errors.pop(key, None)
                self.reset_schedules[key].clear()
                self.policies[key].reconnect()
                self.policies[key].begin(time.monotonic(), True)
                self.submit(key, "fetch", lambda: session.connect(epoch, path))
            return
        if key in {"grok", "grokbot"}:
            dialog = GrokLoginDialog(self) if key == "grok" else GrokBotLoginDialog(self)
            accepted = dialog.exec() == QDialog.Accepted
            source, cookie = (dialog.source, dialog.cookie) if key == "grokbot" else (None, "")
            if key == "grokbot":
                dialog.cookie = ""
            dialog.deleteLater()
            if accepted:
                session = self.sessions[key]
                epoch = session.reset()
                self.snapshots.pop(key, None)
                self.errors.pop(key, None)
                self.reset_schedules[key].clear()
                self.policies[key].reconnect()
                self.policies[key].begin(time.monotonic(), True)
                if key == "grokbot":
                    self.submit(key, "fetch", lambda: session.connect(epoch, source, cookie))
                else:
                    self.submit(key, "fetch", lambda: session.connect(epoch))
            return

        session = self.sessions[key]
        if not add_mode:
            self.policies[key].disconnect()
            epoch = session.reset()
            self.snapshots.pop(key, None)
            self.reset_schedules[key].clear()
        else:
            epoch = session.epoch

        dialog = LoginDialog(key, self)
        if dialog.exec() != QDialog.Accepted:
            dialog.deleteLater()
            if not add_mode:
                self.restore(key)
            return
        transaction, code = dialog.transaction, dialog.code
        dialog.transaction = dialog.code = None
        dialog.deleteLater()
        if add_mode:
            self.snapshots.pop(key, None)
            self.errors.pop(key, None)
            self.reset_schedules[key].clear()
        self.policies[key].reconnect()
        self.policies[key].begin(time.monotonic(), True)
        self.submit(
            key,
            "fetch",
            lambda: session.login(epoch, transaction, code, add_mode=add_mode),
        )

    def add_account(self, key: str) -> None:
        if key in CONFIGS:
            self.login(key, add_mode=True)

    def switch_account(self, key: str, account_id: str | None) -> None:
        if key not in CONFIGS or not account_id or key in self.tasks:
            return
        session = self.sessions[key]
        if not session.switch_account(account_id):
            return
        # Clear stale data & backoff for the new account; keep notifications isolated per account.
        self.snapshots.pop(key, None)
        self.errors.pop(key, None)
        self.reset_schedules[key].clear()
        self.policies[key].reconnect()
        self.refresh(key, True)
        self.render()

    def rename_active_account(self, key: str) -> None:
        if key not in CONFIGS:
            return
        session = self.sessions[key]
        active = session.active_account()
        if active is None:
            return
        alias, ok = QInputDialog.getText(
            self,
            tr("계정 별칭 설정"),
            tr("표시할 별칭을 입력하세요 (비우면 기본 이름 사용):"),
            text=active.alias,
        )
        if ok:
            session.rename_account(active.id, alias)
            self.render()

    def remove_active_account(self, key: str) -> None:
        if key not in CONFIGS:
            return
        session = self.sessions[key]
        active = session.active_account()
        if active is None:
            return
        if (
            QMessageBox.question(
                self,
                tr("계정 삭제"),
                tr("선택한 계정({p0})을 연결 목록에서 삭제할까요?", p0=active.display_name),
            )
            != QMessageBox.Yes
        ):
            return
        self.notifications.reset_account_states(key, active.id)
        session.remove_account(active.id)
        self.snapshots.pop(key, None)
        self.errors.pop(key, None)
        self.reset_schedules[key].clear()
        if session.tokens is not None:
            self.policies[key].reconnect()
            self.refresh(key, True)
        else:
            self.policies[key].disconnect()
        self.render()

    def disconnect(self, key):
        self.policies[key].disconnect()
        self.snapshots.pop(key, None)
        self.reset_schedules[key].clear()
        if key in CONFIGS:
            for acc in self.sessions[key].list_accounts():
                self.notifications.reset_account_states(key, acc.id)
        else:
            self.notifications.reset_account_states(key, "default")
        try:
            self.sessions[key].reset(delete=True)
            self.errors.pop(key, None)
        except ProviderError as exc:
            self.errors[key] = exc.code
        self.render()

    def refresh(self, key, manual=False, *, bypass_backoff: bool | None = None):
        if self.debug_config.enabled:
            return
        if key in self.tasks or self.sessions[key].tokens is None:
            return
        now = time.monotonic()
        if manual and self.prefs.refresh_mode == "smart":
            if self.smart_policy.promote_active():
                AppLog.event("Refresh", f"Manual refresh ({key}) promoted smart mode to active")
        policy = self.policies[key]
        if policy.begin(now, manual, bypass_backoff=bypass_backoff) is None:
            return
        # Push next automatic tick forward by a full interval so out-of-band fetches never double-fire.
        policy.defer_auto(now, self._effective_interval())
        self._last_any_fetch_mono = now
        if manual:
            self._refresh_feedback_until = max(
                self._refresh_feedback_until, now + MIN_REFRESH_FEEDBACK_SECONDS
            )
        session = self.sessions[key]
        epoch = session.epoch
        self.submit(key, "fetch", lambda: session.fetch(epoch))

    def refresh_all(self, manual: bool = True):
        for key in self.sessions:
            self.refresh(key, manual)

    def refresh_on_window_open(self) -> None:
        """Promote smart mode to active and refresh (bypassing backoff) with 10s debounce."""
        if self.closed or self.debug_config.enabled:
            return
        self._maybe_fetch_codex_announcement()
        now = time.monotonic()
        if self.prefs.refresh_mode == "smart":
            if self.smart_policy.promote_active():
                interval = self._effective_interval()
                for policy in self.policies.values():
                    policy.reschedule(now, interval)
                self._sync_quick_controls()
        if now - self._last_any_fetch_mono < 10.0:
            return
        for key in self.sessions:
            self.refresh(key, manual=True, bypass_backoff=True)

    def refresh_on_wake(self) -> None:
        """Triggered 3s after Windows resume from sleep; respects failure backoff."""
        if self.closed or self.debug_config.enabled:
            return
        AppLog.event("Refresh", "System resumed from sleep; triggering usage refresh")
        for key in self.sessions:
            if self.sessions[key].tokens is not None and not self.policies[key].halted:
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
        now = time.monotonic()
        if (
            self.errors.get("grok")
            and self.sessions["grok"].tokens is not None
            and "grok" not in self.tasks
        ):
            revision = self.sessions["grok"].auth_store.revision()
            if revision is not None and revision != self.grok_auth_revision:
                self.grok_auth_revision = revision
                self.policies["grok"].reconnect()
        bot = self.sessions["grokbot"]
        if (
            self.errors.get("grokbot")
            in {"AUTH_REQUIRED", "LOCAL_AUTH_MISSING", "INVALID_SESSION", "STORAGE_ERROR"}
            and bot.tokens is not None
            and bot.source == "cursor"
            and "grokbot" not in self.tasks
            and now - self.policies["grokbot"].last_start >= 10
        ):
            revision = bot.revision()
            if revision is not None and revision != self.grokbot_auth_revision:
                self.grokbot_auth_revision = revision
                self.policies["grokbot"].reconnect()

        for key in self.sessions:
            # Precision reset verification (+1s/+10s/+30s past reset_at_utc) respects backoff.
            if self.reset_schedules[key].pop_due(now):
                AppLog.event("Refresh", f"{key} precision reset verification triggered")
                self.refresh(key, manual=True, bypass_backoff=False)
            else:
                self.refresh(key)
        self.render()

    @staticmethod
    def _primary_utilization(snapshot) -> float | None:
        values = [q.used_percent for q in snapshot.limits if q.used_percent is not None]
        return max(values) if values else None

    @staticmethod
    def _nearest_reset(snapshot) -> datetime | None:
        resets = [q.reset_at_utc for q in snapshot.limits if q.reset_at_utc is not None]
        return min(resets) if resets else None

    def _account_id_for(self, key: str) -> str:
        if key in CONFIGS:
            active = self.sessions[key].active_account()
            if active is not None:
                return active.id
        return "default"

    @Slot(object)
    def completed(self, result):
        task, value, error = result
        if self.tasks.get(task.key) is task:
            self.tasks.pop(task.key)
        if self.closed or task.epoch != self.sessions[task.key].epoch:
            return
        key = task.key
        if task.kind == "restore":
            if error:
                self.errors[key] = error.code
                AppLog.error("Auth", f"{key} credential restore failed: {error.code}")
            elif value:
                self.policies[key].reconnect()
                self.refresh(key)
        else:
            policy = self.policies[key]
            partial = (
                key in {"grok", "grokbot", "antigravity"}
                and not error
                and value.limits
                and all(q.used_percent is None for q in value.limits)
            )
            now_mono = time.monotonic()
            now_utc = datetime.now(UTC)

            if not error and not partial:
                util = self._primary_utilization(value)
                if util is not None and self.prefs.refresh_mode == "smart":
                    if self.smart_policy.update({key: util}):
                        AppLog.event(
                            "Refresh",
                            f"Smart mode transitioned to {self.smart_policy.current_mode} "
                            f"({self._effective_interval()}s)",
                        )
            interval = self._effective_interval()
            policy.finish(
                policy.generation,
                now_mono,
                error.code if error else "USAGE_UNAVAILABLE" if partial else None,
                error.retry_after if error else None,
                0.0 if error else random.uniform(0, 5) if partial else 0.0,
                jitter_fraction=random.uniform(0.0, MAX_JITTER_FRACTION) if error else 0.0,
                interval=interval,
            )
            if error:
                self.errors[key] = error.code
                AppLog.warning("Refresh", f"{key} refresh failed: {error.code}")
                if key == "grok":
                    self.grok_auth_revision = self.sessions["grok"].auth_store.revision()
                if key == "grokbot":
                    self.grokbot_auth_revision = self.sessions[key].revision()
                if error.code in {
                    "STORAGE_ERROR",
                    "REQUEST_REJECTED",
                    "LOCAL_AUTH_MISSING",
                    "INVALID_SESSION",
                    "AGY_NOT_FOUND",
                }:
                    policy.halted = True
            elif partial:
                self.errors[key] = "USAGE_UNAVAILABLE"
                if key == "grok":
                    self.grok_auth_revision = self.sessions["grok"].auth_store.revision()
                elif key == "grokbot":
                    self.grokbot_auth_revision = self.sessions[key].revision()
                previous = self.snapshots.get(key)
                same_period = previous and [
                    (q.key, q.reset_at_utc) for q in previous.limits
                ] == [(q.key, q.reset_at_utc) for q in value.limits]
                if not same_period or not any(q.used_percent is not None for q in previous.limits):
                    self.snapshots[key] = value
            else:
                previous = self.snapshots.get(key)
                self.errors.pop(key, None)
                self.snapshots[key] = value
                self.notifications.check_snapshot(
                    key,
                    PROVIDER_NAMES.get(key, key.title()),
                    self._account_id_for(key),
                    value,
                    previous,
                )
                self.reset_schedules[key].update(self._nearest_reset(value), now_utc, now_mono)
                if key == "codex":
                    self._maybe_fetch_codex_announcement()
        self._sync_quick_controls()
        self.render()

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
            # Sync multi-account bar for Claude & Codex.
            if key in self.account_bars:
                acc_holder, combo, _add, rename_btn, remove_btn = self.account_bars[key]
                accounts = self.sessions[key].list_accounts()
                acc_holder.setVisible(bool(accounts))
                if accounts:
                    active = self.sessions[key].active_account()
                    combo.blockSignals(True)
                    combo.clear()
                    for rec in accounts:
                        combo.addItem(rec.display_name, rec.id)
                    if active is not None:
                        combo.setCurrentIndex(max(0, combo.findData(active.id)))
                    combo.blockSignals(False)
                    rename_btn.setEnabled(active is not None)
                    remove_btn.setEnabled(active is not None)

            policy = self.policies[key]
            snapshot = self.snapshots.get(key)
            error = self.errors.get(key)
            text = MESSAGES.get(
                error, tr("계정 미연결") if self.sessions[key].tokens is None else tr("연결됨")
            )
            if key == "grok" and error == "AUTH_REQUIRED":
                text = tr(
                    "Grok 인증을 자동 갱신할 수 없습니다. 로그인 / 다시 연결에서 CLI 로그인하세요. 로그인 후 자동 복구됩니다."
                )
            if key == "grokbot" and error == "AUTH_REQUIRED":
                text = tr("Grok Bot 웹 인증이 만료되었습니다. 같은 계정으로 로그인한 뒤 다시 연결하세요.")
            if key in {"grok", "grokbot", "antigravity"} and error == "USAGE_UNAVAILABLE":
                text = tr("인증 연결됨 · 서비스가 현재 사용률을 제공하지 않습니다.")
            if key in self.tasks:
                text = tr("인증·사용량 확인 중…")
            if policy.retry_at > now_mono:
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

            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            if not snapshot:
                layout.addWidget(label("—"))
                continue

            if use_pace:
                pts = build_pace_points(key, snapshot)
                if pts:
                    layout.addWidget(
                        PaceGraphWidget(
                            pts,
                            show_remaining=show_remaining,
                            weekdays_only=self.prefs.pace_weekdays_only,
                            now=now,
                        )
                    )

            model_idx = 0
            for quota in snapshot.limits:
                percent = quota.used_percent
                exhausted = exhausted_weekly(quota, key, snapshot) is not None
                shown_used = 100.0 if exhausted else percent
                shown_rem = 0.0 if exhausted else quota.remaining_percent
                if percent is None:
                    row_text = tr("{p0} · 사용률 미제공", p0=quota.label)
                elif exhausted:
                    row_text = tr(
                        "{p0} · 사용 {p1:g}% · 남음 {p2:g}% (주간 한도 소진)",
                        p0=quota.label,
                        p1=shown_used,
                        p2=shown_rem,
                    )
                else:
                    row_text = tr(
                        "{p0} · 사용 {p1:g}% · 남음 {p2:g}%",
                        p0=quota.label,
                        p1=shown_used,
                        p2=shown_rem,
                    )
                if quota.detail:
                    row_text += f" · {quota.detail}"
                lbl = ClickableLabel(row_text)
                lbl.setToolTip(tr("클릭하여 사용량/잔량 표시 전환"))
                lbl.clicked.connect(self.toggle_quota_display_requested.emit)
                layout.addWidget(lbl)

                if shown_used is not None and not use_pace:
                    bar = QProgressBar()
                    bar.setValue(round(min(shown_rem if show_remaining else shown_used, 100)))
                    bar.setTextVisible(False)
                    color_hex = limit_color_hex(quota, key, snapshot, model_index=model_idx)
                    if quota.key.startswith(("weekly_scoped:", "seven_day_")) and quota.key != "seven_day":
                        model_idx += 1
                    bar.setStyleSheet(
                        f"QProgressBar::chunk {{ background-color: {color_hex}; border-radius: 3px; }}"
                    )
                    layout.addWidget(bar)
                if quota.reset_at_utc:
                    seconds = (quota.reset_at_utc - now).total_seconds()
                    remaining = (
                        tr("초기화 확인 대기")
                        if seconds <= 0
                        else tr(
                            "{p0}시간 {p1}분 남음",
                            p0=int(seconds) // 3600,
                            p1=int(seconds) % 3600 // 60,
                        )
                    )
                    formatted_reset = format_clock_time(
                        quota.reset_at_utc, time_format, include_date=True
                    )
                    layout.addWidget(
                        label(tr("초기화 {p0} · {p1}", p0=formatted_reset, p1=remaining))
                    )
                else:
                    layout.addWidget(label(tr("초기화 시간 미제공")))
            for note in snapshot.notes + list(dict.fromkeys(snapshot.warnings)):
                layout.addWidget(label(note))
        self.changed.emit()

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        for session in self.sessions.values():
            session.reset()
        self.pool.clear()
