from __future__ import annotations

import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import (
    QObject,
    QRunnable,
    QSettings,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .application.settings import SettingsService
from .applog import AppLog
from .bar import UsageBar
from .cpu import CpuMonitor
from .data_settings_ui import DataSettingsPage
from .diagnostics import DiagnosticsPage
from .display_editor import DisplayEditor
from .display_options import DisplayOptions
from .formatting import PROVIDER_NAMES, STATUS_PAGE_URLS
from .hotkeys import HotkeyPage, Hotkeys, default_hotkeys
from .i18n import appearance, initialize, language, save_language, tr
from .language_ui import LanguagePage
from .launcher import (
    BATCH,
    FILE_FILTER,
    MODES,
    Launcher,
    LauncherEntry,
    is_web_link,
    uses_file_association,
    validate_web_link,
)
from .oauth import CONFIGS
from .preferences import (
    AppPreferences,
    DebugSimulationConfig,
    LaunchAtLoginManager,
    PreferenceStore,
    UpdateInfo,
)
from .settings_search import SettingsSearch
from .storage import ConfigError, ConfigStore
from .studio import nav_icon
from .usage_ui import UsagePane
from .welcome_ui import WelcomeDialog


class EntryDialog(QDialog):
    def __init__(self, parent, entry: LauncherEntry | None = None, path: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("바로가기 수정") if entry else tr("바로가기 추가"))
        self.resize(620, 470)
        self.entry = entry
        self.result_entry = None
        target = entry.script_path if entry else path
        web = is_web_link(target)
        self.kind = QComboBox()
        self.kind.addItem(tr("파일"), "file")
        self.kind.addItem(tr("웹 링크"), "web")
        self.kind.addItem(tr("폴더"), "folder")
        folder = entry.is_folder if entry else bool(path and not web and Path(path).is_dir())
        self.kind.setCurrentIndex(2 if folder else 1 if web else 0)
        self.folder = QLineEdit(target if folder else "")
        self.folder_row = self.path_row(self.folder, self.choose_folder)
        self.name = QLineEdit(entry.name if entry else "" if web else Path(path).stem)
        if folder and not entry:
            self.name.setText(Path(path).name or path)
        self.script = QLineEdit("" if web or folder else target)
        self.url = QLineEdit(target if web else "")
        self.url.setPlaceholderText("https://example.com")
        self.cwd = QLineEdit(
            entry.working_directory
            if entry
            else str(Path(path).parent)
            if path and not web
            else ""
        )
        self.args = QTextEdit()
        self.args.setPlainText("\n".join(entry.arguments) if entry else "")
        self.args.setPlaceholderText(tr("한 행에 인수 하나 · 빈 행은 생략됩니다"))
        self.args.setMaximumHeight(90)
        self.mode = QComboBox()
        for key, label in MODES.items():
            self.mode.addItem(label, key)
        if entry:
            self.mode.setCurrentIndex(self.mode.findData(entry.console_mode))
        self.favorite = QCheckBox(tr("즐겨찾기"))
        self.multiple = QCheckBox(tr("중복 실행 허용 · 추적 가능한 프로세스에 적용"))
        self.favorite.setChecked(entry.favorite if entry else False)
        self.multiple.setChecked(entry.allow_multiple if entry else False)
        layout = QVBoxLayout(self)
        form = self.form = QFormLayout()
        form.addRow(tr("종류"), self.kind)
        form.addRow(tr("이름"), self.name)
        self.script_row = self.path_row(self.script, self.choose_script)
        self.cwd_row = self.path_row(self.cwd, self.choose_directory)
        form.addRow(tr("프로그램 / 파일"), self.script_row)
        form.addRow(tr("폴더"), self.folder_row)
        form.addRow(tr("링크 주소"), self.url)
        form.addRow(tr("작업 폴더"), self.cwd_row)
        form.addRow(tr("인수"), self.args)
        form.addRow(tr("콘솔"), self.mode)
        form.addRow(self.favorite)
        form.addRow(self.multiple)
        layout.addLayout(form)
        self.note = QLabel(
            tr(
                "Python은 작업 폴더의 .venv를 우선 사용합니다. 실행기가 설치되어 있어야 합니다.\n"
                "HTML·문서·미디어는 Windows 기본 앱으로 엽니다. 콘솔 유지는 CMD·BAT·PowerShell에서 지원합니다."
            )
        )
        self.file_note = self.note.text()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        test = QPushButton(tr("현재 입력으로 시험 실행"))
        test.clicked.connect(self.test_run)
        layout.addWidget(test)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(tr("저장"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.script.textChanged.connect(self.update_modes)
        self.kind.currentIndexChanged.connect(self.update_kind)
        self.update_kind()

    def update_kind(self):
        web = self.kind.currentData() == "web"
        folder = self.kind.currentData() == "folder"
        self.form.setRowVisible(self.folder_row, folder)
        for widget in (self.script_row, self.cwd_row, self.args, self.mode, self.multiple):
            self.form.setRowVisible(widget, not web and not folder)
        self.form.setRowVisible(self.url, web)
        self.note.setText(
            tr("웹 링크는 기본 브라우저로 엽니다. 등록만으로 열리지 않으며, 링크별 CPU와 실행 상태는 추적하지 않습니다.")
            if web
            else tr("실행하면 파일 탐색기에서 폴더를 엽니다. 폴더별 CPU와 실행 상태는 추적하지 않습니다.")
            if folder else self.file_note
        )
        self.update_modes()

    def update_modes(self):
        suffix = Path(self.script.text()).suffix.lower()
        for index in range(self.mode.count()):
            mode = self.mode.itemData(index)
            enabled = (
                mode == "close_on_exit"
                or mode == "keep_open"
                and suffix in BATCH | {".ps1"}
                or mode == "hidden"
                and not uses_file_association(self.script.text())
            )
            self.mode.model().item(index).setEnabled(enabled)
        if not self.mode.model().item(self.mode.currentIndex()).isEnabled():
            self.mode.setCurrentIndex(0)
        self.mode.setItemText(
            0,
            tr("기본 앱으로 열기")
            if uses_file_association(self.script.text())
            else MODES["close_on_exit"],
        )
        accepts_args = not uses_file_association(self.script.text()) or suffix in {".lnk", ".ahk"}
        self.args.setEnabled(accepts_args)

    def path_row(self, edit, callback):
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit)
        button = QPushButton(tr("찾기…"))
        button.clicked.connect(callback)
        row.addWidget(button)
        return widget

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("폴더 선택"), self.folder.text())
        if path:
            self.folder.setText(str(Path(path)))
            if not self.name.text():
                self.name.setText(Path(path).name or path)

    def choose_script(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("프로그램 또는 파일 선택"), "", FILE_FILTER
        )
        if path:
            self.script.setText(str(Path(path)))
            self.cwd.setText(str(Path(path).parent))
            if not self.name.text():
                self.name.setText(Path(path).stem)

    def choose_directory(self):
        path = QFileDialog.getExistingDirectory(self, tr("작업 폴더 선택"))
        if path:
            self.cwd.setText(str(Path(path)))

    def value(self):
        web = self.kind.currentData() == "web"
        if web:
            validate_web_link(self.url.text().strip())
        fields = dict(
            name=self.name.text().strip(),
            script_path=self.url.text().strip() if web else self.script.text(),
            working_directory="" if web else self.cwd.text(),
            arguments=tuple(s for s in self.args.toPlainText().splitlines() if s)
            if self.args.isEnabled() and not web
            else (),
            console_mode="close_on_exit" if web else self.mode.currentData(),
            favorite=self.favorite.isChecked(),
            allow_multiple=self.multiple.isChecked() if not web else False,
        )
        fields['is_folder'] = self.kind.currentData() == 'folder'
        if fields['is_folder']:
            folder = self.folder.text()
            if not folder:
                raise ValueError(tr("폴더를 선택하세요."))
            folder = str(Path(folder))
            fields.update(script_path=folder, working_directory=folder, arguments=(),
                          console_mode="close_on_exit", allow_multiple=False)
        value = replace(self.entry, **fields) if self.entry else LauncherEntry(**fields)
        value.validate()
        return value

    def save(self):
        try:
            self.result_entry = self.value()
        except ValueError as exc:
            QMessageBox.warning(self, tr("입력 확인"), str(exc))
            return
        self.accept()

    def test_run(self):
        try:
            value = self.value()
            # Keep the same unsaved identity across repeated test clicks.
            if self.entry is None:
                self.entry = value
            self.parent().launch(value)
        except ValueError as exc:
            QMessageBox.warning(self, tr("입력 확인"), str(exc))


class WorkerSignals(QObject):
    done = Signal(object)


class Worker(QRunnable):
    def __init__(self, kind, operation):
        super().__init__()
        self.kind = kind
        self.operation = operation
        self.signals = WorkerSignals()

    def run(self):
        try:
            value = self.operation()
            self.signals.done.emit((self, self.kind, value, None))
        except Exception as exc:
            self.signals.done.emit((self, self.kind, None, str(exc)))


class MainWindow(QMainWindow):
    def __init__(self, store: ConfigStore, tray_enabled=True, *, debug_ui=False, autostart=None):
        super().__init__()
        self.store = store
        self.debug_ui = bool(debug_ui)
        self.pref_store = PreferenceStore(store.directory)
        self.prefs = self.pref_store.load()
        self.autostart = autostart or LaunchAtLoginManager()
        self.latest_update: UpdateInfo | None = None
        self._simulated_update = False
        self.entries = []
        self.statuses = {}
        self.launcher = Launcher()
        self.update_pool = QThreadPool(self)
        self.update_pool.setMaxThreadCount(1)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.pending = set()
        self.launch_pending = set()
        self.polling = False
        self.cpu_values = {}
        self.cpu_monitor = None
        self.cpu_pending = False
        self.cpu_last = 0.0
        self.quitting = False
        self.tray_available = tray_enabled and QSystemTrayIcon.isSystemTrayAvailable()
        self.setWindowTitle(tr("UsageDesk {p0} · Claude / Codex / Grok 사용량", p0=__version__))
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1040, available.width() - 40), min(920, available.height() - 80))
        self.setMinimumSize(720, 480)
        self.setAcceptDrops(True)
        assets_dir = Path(__file__).parent / "assets"
        icon = QIcon(str(assets_dir / "usagedesk.ico"))
        QApplication.instance().setWindowIcon(icon)
        self.setWindowIcon(icon)

        # SnowUI Dashboard + shadcn/ui shell: Left Navigation Sidebar + Top Header + Hidden QTabWidget
        shell = QWidget()
        shell.setObjectName("appShell")
        outer = QVBoxLayout(shell)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        top = QFrame()
        top.setObjectName('studioHeader')
        top_line = QHBoxLayout(top)
        top_line.setContentsMargins(14, 8, 16, 8)
        outer.addWidget(top)
        shell_layout = QHBoxLayout()
        outer.addLayout(shell_layout, 1)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(178)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(9, 10, 9, 10)
        side_layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(2, 0, 2, 0)
        brand_row.setSpacing(10)
        brand_icon = QLabel()
        brand_pix = QPixmap(str(assets_dir / "usagedesk-icon.png"))
        if not brand_pix.isNull():
            brand_icon.setPixmap(
                brand_pix.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        brand_text_col = QVBoxLayout()
        brand_text_col.setContentsMargins(0, 0, 0, 0)
        brand_text_col.setSpacing(1)
        brand_title = QLabel("UsageDesk")
        brand_title.setObjectName("brandTitle")
        version_badge = QLabel(f"v{__version__}")
        version_badge.setObjectName("versionBadge")
        version_badge.setSizePolicy(version_badge.sizePolicy().horizontalPolicy(), version_badge.sizePolicy().verticalPolicy())
        brand_text_col.addWidget(brand_title)
        ver_row = QHBoxLayout()
        ver_row.setContentsMargins(0, 0, 0, 0)
        ver_row.addWidget(version_badge)
        ver_row.addStretch()
        brand_text_col.addLayout(ver_row)
        brand_row.addWidget(brand_icon)
        brand_row.addLayout(brand_text_col, 1)
        brand = QWidget()
        brand.setFixedWidth(158)
        brand.setLayout(brand_row)
        top_line.addWidget(brand)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[int, QPushButton] = {}

        self.view_state = QSettings(str(store.directory / 'view.ini'), QSettings.IniFormat)
        self._nav_sections = {}

        self.pages = {
            0: ('usage', tr('사용량·계정')), 1: ('programs', tr('바로가기')),
            2: ('hotkeys', tr('단축키')), 3: ('general', tr('일반·업데이트')),
            4: ('classic', tr('전체 바')), 5: ('data', tr('데이터·알림')),
            6: ('diagnostics', tr('연결 진단')),
            8: ('capsule', tr('집중 캡슐')), 9: ('tray', tr('트레이 한 칸')),
            10: ('orbit', tr('플로팅 버튼')), 11: ('taskbar', tr('작업 표시줄')),
            12: ('services', tr('서비스 배치')), 13: ('colors', tr('모양·색상')),
            14: ('graph', tr('그래프·시간')),
        }
        self.studio_page = 0
        self.sections = []
        def section(title, indices):
            sec = QPushButton()
            sec.setObjectName("navSectionLabel")
            sec.setCheckable(True)
            sec.setCursor(Qt.PointingHandCursor)
            sec.setAccessibleName(title)
            self.sections.append(sec)
            side_layout.addWidget(sec)
            group_key = 'nav/' + self.pages[indices[0]][0]
            def expand(opened):
                sec.setText(('-   ' if opened else '+   ') + title)
                for i in indices:
                    self._nav_buttons[i].setVisible(opened)
                self.view_state.setValue(group_key, opened)
            sec.setContextMenuPolicy(Qt.CustomContextMenu)
            sec.customContextMenuRequested.connect(lambda pos: self.section_menu(sec, pos, self.sections))
            for i in indices:
                key, name = self.pages[i]
                button = QPushButton(nav_icon(key), name)
                button.setProperty('nav', True)
                button.setCheckable(True)
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(lambda _, index=i: self.navigate(index))
                self._nav_group.addButton(button, i)
                self._nav_buttons[i] = button
                self._nav_sections[i] = sec
                side_layout.addWidget(button)
            sec.toggled.connect(expand)
            opened = self.view_state.value(group_key, False, type=bool)
            sec.setChecked(opened)
            expand(opened)
        section(tr('사용량 관리'), (0, 14, 5, 6))
        section(tr('화면과 실행'), (12, 4, 8, 9, 10, 11, 13, 1))
        section(tr('환경 설정'), (2, 3))
        side_layout.addStretch()

        self.theme_buttons = {}
        theme_row = QHBoxLayout()
        theme_row.setSpacing(2)
        theme_group = QButtonGroup(self)
        for key, text in [('system', tr('시스템')), ('light', tr('라이트')), ('dark', tr('다크'))]:
            button = QPushButton(text)
            button.setProperty('themeSwitch', True)
            button.setAccessibleName(tr('앱 테마') + ' · ' + text)
            button.setCheckable(True)
            button.setChecked(key == appearance())
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, value=key: self.change_theme(value))
            theme_group.addButton(button)
            theme_row.addWidget(button, 1)
            self.theme_buttons[key] = button
        side_layout.addLayout(theme_row)
        rail = QScrollArea()
        rail.setFixedWidth(192)
        rail.setFrameShape(QFrame.NoFrame)
        rail.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rail.setWidgetResizable(True)
        rail.setWidget(sidebar)
        self.nav_rail = rail
        def restore_rail():
            scroll = rail.verticalScrollBar()
            scroll.setValue(self.view_state.value('nav/scroll', 0, type=int))
            scroll.valueChanged.connect(lambda v: self.view_state.setValue('nav/scroll', v))
        QTimer.singleShot(0, rail, restore_rail)
        shell_layout.addWidget(rail)

        main_content = QWidget()
        main_content.setObjectName("mainContent")
        content_layout = QVBoxLayout(main_content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("pageHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(24, 14, 24, 14)
        header_layout.setSpacing(2)
        self._page_title = QLabel(tr("사용량"))
        self._page_title.setObjectName("pageTitle")
        self._page_subtitle = QLabel("")
        self._page_subtitle.setObjectName("pageSubtitle")
        self._page_subtitle.setWordWrap(True)
        self.crumb = QLabel()
        self.crumb.setProperty('muted', True)
        header_layout.addWidget(self.crumb)
        header_layout.addWidget(self._page_title)
        header_layout.addWidget(self._page_subtitle)
        content_layout.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().hide()
        content_layout.addWidget(self.tabs, 1)
        shell_layout.addWidget(main_content, 1)
        self.setCentralWidget(shell)

        self._page_meta: dict[int, tuple[str, str]] = {
            0: (
                tr("사용량"),
                tr("연결된 AI 서비스의 실시간 한도, 페이스 그래프, 다중 계정을 관리합니다."),
            ),
            1: (
                tr("바로가기"),
                tr("프로그램, 파일, 폴더, 웹 링크를 등록하고 바로 엽니다."),
            ),
            2: (
                tr("단축키 설정"),
                tr("어디서나 바와 사용량 창을 제어할 Windows 전역 단축키를 지정합니다."),
            ),
            3: (
                tr("일반 설정"),
                tr("언어, 창 테마, 자동 시작, 업데이트, 기본값 복원을 관리합니다."),
            ),
            4: (
                tr("바 표시"),
                tr("바 모양, 배치, 모니터, 표시할 한도와 프로그램을 구성합니다."),
            ),
            5: (
                tr("데이터·알림"),
                tr("스마트 갱신 주기, 임계치 Windows 알림, 그래프 스타일, 시간 형식을 설정합니다."),
            ),
            6: (
                tr("연결 진단"),
                tr("서비스 연결 상태와 최근 로그를 점검하고 민감정보가 가려진 리포트를 내보냅니다."),
            ),
        }

        self.usage = UsagePane(self.store.directory, self, prefs=self.prefs)
        self.settings_service = SettingsService(self.pref_store, self.usage.notifications)
        self.usage.notifications.emit = self.show_tray_notification
        self.usage.toggle_quota_display_requested.connect(self.toggle_quota_display)
        self.usage.open_diagnostics_requested.connect(lambda: self.open_tab(6))
        self.usage.graph_style_toggled.connect(self.set_graph_style)
        self.tabs.addTab(self.usage, tr("사용량"))
        programs = QWidget()
        layout = QVBoxLayout(programs)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(12)
        self.banner = QLabel(
            tr("파일·폴더를 끌어 놓거나 추가에서 웹 링크를 등록하세요. 등록만으로 열리지 않습니다.")
        )
        self.banner.setProperty("muted", True)
        self.banner.setWordWrap(True)
        layout.addWidget(self.banner)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.edit())
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.edit_buttons = []
        for idx_btn, (label, callback) in enumerate([
            (tr("추가"), self.add),
            (tr("수정"), self.edit),
            (tr("삭제"), self.remove),
            (tr("실행"), self.run_selected),
            (tr("위로"), lambda: self.move(-1)),
            (tr("아래로"), lambda: self.move(1)),
            (tr("폴더 열기"), self.open_folder),
        ]):
            button = QPushButton(label)
            if idx_btn == 0:
                button.setProperty("variant", "primary")
            elif idx_btn == 2:
                button.setProperty("variant", "danger")
            button.clicked.connect(callback)
            self.edit_buttons.append(button)
            row.addWidget(button)
        row.addStretch()
        self.list.currentItemChanged.connect(self.update_folder_button)
        layout.addLayout(row)
        self.recover_button = QPushButton(tr("마지막 정상 백업으로 복구"))
        self.recover_button.clicked.connect(self.recover)
        layout.addWidget(self.recover_button)
        self.tabs.addTab(programs, tr("바로가기"))
        self.tabs.setCurrentIndex(0)
        self.bar = UsageBar(self, self.usage, self.store.directory)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(tr("UsageDesk · Claude / Codex / Grok · 클릭하여 사용량 확인"))
        self.tray.activated.connect(self.tray_activated)
        try:
            self.entries = self.store.load()
        except (OSError, ConfigError) as exc:
            self.banner.setText(
                tr("설정 읽기 실패: {p0}\n변경·실행을 잠갔습니다. 원본은 보존되어 있습니다.", p0=exc)
            )
        self.hotkeys = Hotkeys(
            self.store.directory,
            {
                "toggle": self.toggle_bar,
                "usage": lambda: self.open_tab(0),
                "programs": self.show_program_menu,
                "refresh": self.usage.refresh_all,
            },
            blocked=self.editing_hotkeys,
        )
        self.hotkey_page = HotkeyPage(self.hotkeys)
        self.tabs.addTab(self.hotkey_page, tr("단축키 설정"))
        self.language_page = LanguagePage(self)
        self.tabs.addTab(self.language_page, tr("일반 설정"))
        self.display_page = QWidget()
        self.display_layout = QVBoxLayout(self.display_page)
        self.display_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.display_page, tr("바 표시"))
        self.data_page = DataSettingsPage(self)
        self.tabs.addTab(self.data_page, tr("데이터·알림"))
        self._diagnostics_page = None
        diagnostics_host = QWidget()
        self.diagnostics_layout = QVBoxLayout(diagnostics_host)
        self.diagnostics_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(diagnostics_host, tr("연결 진단"))
        self._display_editor = None
        self.search = SettingsSearch(self)
        top_line.addWidget(self.search, 1)
        content_layout.insertWidget(1, self.search.results)
        self.tabs.currentChanged.connect(self.settings_tab_changed)
        initial_group = self._nav_sections[self.tabs.currentIndex()]
        was_open = initial_group.isChecked()
        self._sync_nav_header(self.tabs.currentIndex())
        if not was_open and self.view_state.contains('nav/initialized'):
            initial_group.setChecked(False)
        self.view_state.setValue('nav/initialized', True)
        QApplication.instance().aboutToQuit.connect(self.hotkeys.close)
        self.destroyed.connect(self.hotkeys.close)
        self.render()
        if self.tray_available:
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        self.statusBar().showMessage(
            self.hotkeys.error or tr("준비 · 계정 없이 프로그램을 실행할 수 있습니다.")
        )

    def show_tray_notification(self, title: str, message: str) -> None:
        if self.tray_available and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.Information, 6000)

    def has_unacknowledged_update(self) -> bool:
        if self._simulated_update:
            return True
        if self.latest_update is None:
            return False
        return self.prefs.acknowledged_version != self.latest_update.version

    def toggle_quota_display(self) -> None:
        self.bar.toggle_quota_display()

    def set_graph_style(self, style: str, weekdays_only: bool) -> None:
        updated = replace(
            self.prefs,
            graph_style=style,
            pace_weekdays_only=bool(weekdays_only),
        ).sanitized()
        try:
            self.prefs = self.settings_service.save(updated)
        except OSError as exc:
            self.statusBar().showMessage(str(exc))
            return
        self.usage.set_preferences(self.prefs)
        if hasattr(self, "data_page"):
            self.data_page.load_from_owner()

    def apply_data_preferences(self, prefs: AppPreferences, notif_config) -> None:
        self.prefs = self.settings_service.save(prefs, notif_config)
        self.usage.set_preferences(self.prefs)
        self.bar.refresh()
        self.render()

    def apply_debug_simulation(self, config: DebugSimulationConfig) -> None:
        self._simulated_update = bool(config.enabled and config.simulate_update)
        self.usage.apply_debug_simulation(config)
        self.bar.refresh()
        self.render()

    def reset_all_defaults(self) -> str:
        # Preserve connected accounts and registered programs; reset display, data, alerts, hotkeys.
        try:
            self.prefs = self.settings_service.reset(self.prefs)
            self.language_page.updates.sync()
        except OSError as exc:
            return str(exc)
        self.usage.set_preferences(self.prefs)
        if not self.bar.apply_options(DisplayOptions()):
            return tr("표시 설정을 저장할 수 없습니다.")
        hotkey_error = ""
        try:
            self.hotkeys.apply(default_hotkeys())
            self.hotkey_page.load_recommended()
        except (OSError, ValueError) as exc:
            hotkey_error = str(exc)
            self.hotkey_page.status.setText(hotkey_error)
        self.reset_display_editor()
        self.data_page.load_from_owner()
        self.search.capture(2)
        self.search.capture(5)
        self.render()
        if hotkey_error:
            return hotkey_error
        AppLog.event("Settings", "Reset display, data, notification, and hotkey settings to defaults")
        return ""

    def open_onboarding(self) -> None:
        dialog = WelcomeDialog(self, self)
        dialog.exec()
        dialog.deleteLater()
        if not self.prefs.onboarding_completed:
            self.prefs = replace(self.prefs, onboarding_completed=True)
            try:
                self.pref_store.save(self.prefs)
            except OSError:
                pass

    def change_theme(self, key):
        try:
            save_language(self.store.directory, language(), key)
        except (OSError, ValueError) as exc:
            self.theme_buttons[appearance()].setChecked(True)
            QMessageBox.warning(self, tr('저장 실패'), str(exc))
            return
        initialize(self.store.directory, QApplication.instance())
        combo = self.language_page.appearance
        combo.setCurrentIndex(combo.findData(key))

    def check_for_updates(self) -> None:
        self.open_tab(self.tabs.indexOf(self.language_page))
        self.language_page.language_scroll.ensureWidgetVisible(self.language_page.updates)
        self.language_page.updates.check(manual=True)

    def editing_hotkeys(self):
        return self.isActiveWindow() and self.tabs.currentIndex() == 2

    def toggle_bar(self):
        if self.bar.display_visible():
            self.bar.tray_only()
        else:
            self.bar.restore_bar()

    def show_program_menu(self):
        from PySide6.QtGui import QCursor

        previous = getattr(self, "hotkey_program_menu", None)
        if previous:
            previous.close()
            previous.deleteLater()
        self.hotkey_program_menu = QMenu(self)
        if not self.entries:
            self.hotkey_program_menu.addAction(tr("바로가기 추가"), self.add)
        for entry in self.entries:
            self.hotkey_program_menu.addAction(
                entry.name.replace("&", "&&"), lambda e=entry: self.launch(e)
            )
        self.hotkey_program_menu.popup(QCursor.pos())

    def selected(self):
        item = self.list.currentItem()
        return next((e for e in self.entries if item and e.id == item.data(Qt.UserRole)), None)

    def render(self):
        self.bar.refresh()
        selected = self.selected()
        self.list.clear()
        for entry in self.entries:
            status = self.statuses.get(entry.id, tr("아직 실행하지 않음"))
            mode = (
                tr("기본 브라우저로 열기")
                if is_web_link(entry.script_path)
                else tr("파일 탐색기에서 열기") if entry.is_folder
                else MODES[entry.console_mode]
            )
            item = QListWidgetItem(
                f"{'★ ' if entry.favorite else ''}{entry.name}\n{entry.script_path}\n{mode} · {status}"
            )
            item.setData(Qt.UserRole, entry.id)
            item.setToolTip(
                entry.script_path
                if entry.is_folder or is_web_link(entry.script_path)
                else tr("{p0}\n작업 폴더: {p1}", p0=entry.script_path, p1=entry.working_directory)
            )
            self.list.addItem(item)
            if selected and entry.id == selected.id:
                self.list.setCurrentItem(item)
        for button in self.edit_buttons:
            button.setEnabled(not self.store.blocked)
        self.update_folder_button()
        self.recover_button.setVisible(self.store.can_recover())

        menu = QMenu(self)
        menu.addAction(tr("사용량 열기"), lambda: self.open_tab(0))
        menu.addAction(tr("사용량 새로고침"), self.usage.refresh_all)
        sub = menu.addMenu(tr("바로가기"))
        if not self.entries:
            sub.addAction(tr("바로가기 추가"), self.add).setEnabled(not self.store.blocked)
        for entry in sorted(self.entries, key=lambda e: not e.favorite):
            sub.addAction(entry.name.replace("&", "&&"), lambda e=entry: self.launch(e)).setEnabled(
                not self.store.blocked
            )
        toggle_act = menu.addAction(tr("사용량 / 잔량 전환"), self.toggle_quota_display)
        toggle_act.setCheckable(True)
        toggle_act.setChecked(self.bar.options.quota_display == "remaining")

        multi_providers = [
            key
            for key in CONFIGS
            if len(self.usage.sessions[key].list_accounts()) > 1
        ]
        if multi_providers:
            acc_root = menu.addMenu(tr("계정 전환"))
            for key in multi_providers:
                session = self.usage.sessions[key]
                active = session.active_account()
                p_menu = acc_root.addMenu(PROVIDER_NAMES.get(key, key.title()))
                for rec in session.list_accounts():
                    act = p_menu.addAction(rec.display_name.replace("&", "&&"))
                    act.setCheckable(True)
                    act.setChecked(active is not None and rec.id == active.id)
                    act.triggered.connect(
                        lambda checked=False, k=key, aid=rec.id: self.usage.switch_account(k, aid)
                    )

        connected_keys = [
            key
            for key in STATUS_PAGE_URLS
            if key in self.usage.sessions and self.usage.sessions[key].tokens is not None
        ]
        if connected_keys:
            status_menu = menu.addMenu(tr("서비스 상태 페이지"))
            for key in connected_keys:
                pname = PROVIDER_NAMES.get(key, key.title())
                url = STATUS_PAGE_URLS[key]
                status_menu.addAction(
                    tr("{p0} 상태 페이지", p0=pname),
                    lambda u=url: QDesktopServices.openUrl(QUrl(u)),
                )

        menu.addSeparator()
        restore = menu.addAction(tr("집중 캡슐 다시 표시"), self.bar.compact.restore_capsule)
        restore.setVisible(self.bar.compact.capsule_folded)
        menu.aboutToShow.connect(lambda: restore.setVisible(self.bar.compact.capsule_folded))
        menu.addAction(tr("사용량 바 표시"), self.bar.restore_bar)
        menu.addAction(tr("트레이 전용으로 숨기기"), self.bar.tray_only)
        monitors = menu.addMenu(tr("모니터로 이동"))
        monitors.setObjectName("monitorMenu")
        self.bar.populate_monitor_menu(monitors)
        monitors.aboutToShow.connect(lambda: self.bar.populate_monitor_menu(monitors))
        menu.addSeparator()
        settings = menu.addMenu(tr("설정"))
        settings.addAction(tr("바 표시"), lambda: self.open_settings(4))
        settings.addAction(tr("바로가기 관리"), lambda: self.open_settings(1))
        settings.addAction(tr("단축키 설정"), lambda: self.open_settings(2))
        settings.addAction(tr("일반 설정"), lambda: self.open_settings(3))
        settings.addAction(tr("데이터·알림"), lambda: self.open_settings(5))
        settings.addAction(tr("연결 진단"), lambda: self.open_settings(6))
        menu.addAction(tr("바 위치 초기화"), self.bar.reset_position)
        menu.addAction(
            tr("설정 폴더 열기"),
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.directory))),
        )
        update_label = (
            tr("● 업데이트 확인 (새 버전)")
            if self.has_unacknowledged_update()
            else tr("업데이트 확인")
        )
        self.update_action = menu.addAction(update_label, self.check_for_updates)
        menu.addSeparator()
        menu.addAction(tr("정보 및 라이선스"), self.show_licenses)
        menu.addAction(tr("종료"), self.quit)
        previous = getattr(self, "tray_menu", None)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        if previous:
            previous.deleteLater()

    def show_licenses(self):
        root = (
            Path(sys.executable).parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2]
        )
        box = QMessageBox(self)
        box.setWindowTitle(tr("UsageDesk · 라이선스"))
        box.setText(
            tr(
                "UsageDesk: MIT\nQt / PySide6 / shiboken6: LGPL-3.0\n포함 라이브러리의 원본 고지와 소스 제공·교체 안내를 확인하세요."
            )
        )
        button = box.addButton(tr("배포 고지 열기"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() == button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(root / "DISTRIBUTION.md")))

    def commit(self, entries):
        try:
            self.store.save(entries)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr("저장 실패"), tr("기존 목록을 유지합니다.\n{p0}", p0=exc))
            self.render()
            return False
        self.entries = entries
        self.render()
        return True

    def add(self, checked=False, path=""):
        if self.store.blocked:
            return
        if len(self.entries) >= 100:
            QMessageBox.warning(self, tr("등록 제한"), tr("프로그램은 최대 100개입니다."))
            return
        dialog = EntryDialog(self, path=path)
        if dialog.exec() == QDialog.Accepted:
            self.commit([*self.entries, dialog.result_entry])

    def edit(self):
        entry = self.selected()
        if entry is None or self.store.blocked:
            return
        dialog = EntryDialog(self, entry)
        if dialog.exec() == QDialog.Accepted:
            self.commit([dialog.result_entry if e.id == entry.id else e for e in self.entries])

    def remove(self):
        entry = self.selected()
        if (
            entry
            and QMessageBox.question(
                self, tr("등록 삭제"), tr("등록 정보를 삭제할까요? 실행 파일은 유지됩니다.")
            )
            == QMessageBox.Yes
        ):
            self.commit([e for e in self.entries if e.id != entry.id])

    def move(self, direction):
        entry = self.selected()
        if not entry:
            return
        index = self.entries.index(entry)
        other = index + direction
        if 0 <= other < len(self.entries):
            entries = list(self.entries)
            entries[index], entries[other] = entries[other], entries[index]
            self.commit(entries)

    def open_folder(self):
        if (entry := self.selected()) and not is_web_link(entry.script_path):
            if entry.is_folder:
                self.run_selected()
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(entry.script_path).parent)))

    def update_folder_button(self, *_):
        selected = self.selected()
        self.edit_buttons[-1].setEnabled(
            not self.store.blocked
            and selected is not None
            and not is_web_link(selected.script_path)
        )

    def recover(self):
        if (
            QMessageBox.question(
                self, tr("설정 복구"), tr("손상 원본을 별도로 보존하고 마지막 정상 백업을 복구할까요?")
            )
            != QMessageBox.Yes
        ):
            return
        try:
            self.entries = self.store.recover()
            self.banner.setText(
                tr("백업 복구 완료. 손상 원본은 설정 폴더의 .corrupt 파일로 보존했습니다.")
            )
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr("복구 실패"), str(exc))
        self.render()

    def run_selected(self):
        if entry := self.selected():
            self.launch(entry)

    def submit(self, kind, operation):
        worker = Worker(kind, operation)
        self.pending.add(worker)
        worker.signals.done.connect(self.completed)
        pool = self.update_pool if kind[0] in ("update_check", "update_download") else self.pool
        pool.start(worker)

    def launch(self, entry):
        if self.store.blocked or self.quitting:
            return
        if entry.id in self.launch_pending:
            self.statusBar().showMessage(tr("같은 항목의 실행 요청을 처리 중입니다."))
            return
        self.launch_pending.add(entry.id)
        # No file checks or process creation on the GUI thread.
        self.statusBar().showMessage(tr("실행 요청 확인 중…"))
        self.submit(("launch", entry.id), lambda: self.launcher.start(entry))

    def poll(self):
        if self.polling or self.quitting:
            return
        if self.launcher.needs_poll:
            self.polling = True
            self.submit(("poll", None), self.launcher.poll)
        enabled = self.bar.options.cpu_ai or self.bar.options.cpu_programs
        if enabled and not self.cpu_pending and time.monotonic() - self.cpu_last >= 2:
            self.cpu_pending = True
            self.cpu_last = time.monotonic()
            ai = self.bar.options.cpu_ai
            entries = list(self.entries) if self.bar.options.cpu_programs else []
            self.submit(("cpu", None), lambda: self.sample_cpu(entries, ai))
        elif not enabled and not self.cpu_pending:
            self.cpu_values = {}
            self.cpu_monitor = None

    def sample_cpu(self, entries, ai):
        if self.cpu_monitor is None:
            self.cpu_monitor = CpuMonitor()
        roots = {}
        for entry in entries:
            if entry.is_folder or uses_file_association(entry.script_path):
                roots[entry.id] = None
            else:
                roots[entry.id] = {
                    p.pid for p in self.launcher.processes.get(entry.id, []) if p.poll() is None
                }
        return self.cpu_monitor.sample(roots, ai)

    @Slot(object)
    def completed(self, result):
        worker, (kind, entry_id), value, error = result
        self.pending.discard(worker)
        if self.quitting:
            return
        if kind == "update_check":
            self.language_page.updates.checked(value, error)
            return
        if kind == "update_download":
            self.language_page.updates.downloaded(value, error)
            return
        if kind == "cpu":
            self.cpu_pending = False
            self.cpu_values = value if not error else {}
            self.bar.refresh()
            return
        if kind == "launch":
            self.launch_pending.discard(entry_id)
        if kind == "poll":
            self.polling = False
            if not error and any(self.statuses.get(k) != v for k, v in value.items()):
                self.statuses.update(value)
                self.render()
        elif error:
            self.statusBar().showMessage(tr("실행 실패 · 경로와 콘솔 설정을 확인하세요."))
            QMessageBox.warning(self, tr("실행 실패"), error)
        else:
            self.statuses[entry_id] = (
                tr("실행 요청 완료 · 프로세스 추적 중")
                if value is not None
                else tr("파일 연결로 실행 요청 완료 · 프로세스 추적 불가")
            )
            self.statusBar().showMessage(
                tr("실행 요청 완료 · PID {p0}", p0=value)
                if value is not None
                else tr("Windows 파일 연결로 실행 요청 완료 · 실행 상태와 중복 여부는 추적할 수 없습니다.")
            )
            self.render()

    @property
    def diagnostics_page(self):
        if self._diagnostics_page is None:
            self._diagnostics_page = DiagnosticsPage(self)
            self.diagnostics_layout.addWidget(self._diagnostics_page)
        return self._diagnostics_page

    @property
    def display_editor(self):
        if self._display_editor is None:
            self.reset_display_editor()
        return self._display_editor

    def reset_display_editor(self):
        old = self._display_editor
        if old is not None:
            self.display_layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self._display_editor = DisplayEditor(self)
        self.display_layout.addWidget(self.display_editor)
        self.display_editor.go(self.pages[self.studio_page][0] if self.studio_page in (4,8,9,10,11,12,13) else 'classic')
        if hasattr(self, "search"):
            self.search.capture(4)

    def section_menu(self, button, point, sections):
        menu = QMenu(button)
        for text, opened in ((tr('모두 펼치기'), True), (tr('모두 접기'), False)):
            menu.addAction(text, lambda checked=False, value=opened: [s.setChecked(value) for s in sections])
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(button.mapToGlobal(point))

    def navigate(self, index):
        page = 4 if 8 <= index <= 13 else 5 if index == 14 else index
        self.tabs.setCurrentIndex(page)
        self._sync_nav_header(index)
        if page == 4:
            self.display_editor.go(self.pages[index][0])
        if page == 5:
            self.data_page.show_graph(index == 14)

    def _sync_nav_header(self, index: int) -> None:
        self.studio_page = index
        self.crumb.setText(self._nav_sections[index].accessibleName() + '   /   ' +
                           (tr('바 표시') if index in (4, 8, 9, 10, 11, 12, 13) else tr('설정')))
        if index in self._nav_sections:
            self._nav_sections[index].setChecked(True)
        btn = self._nav_buttons.get(index)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        title, subtitle = self._page_meta.get(index, ("UsageDesk", ""))
        subtitle = {
            4: tr('서비스 한도와 자주 쓰는 프로그램을 한 줄에 표시합니다.'),
            8: tr('한 서비스에 집중하고 화살표로 다른 서비스를 확인합니다.'),
            9: tr('알림 영역의 앱 아이콘을 누르면 전체 사용량이 열립니다.'),
            10: tr('버튼 위치에 맞춰 펼침 방향을 바꿉니다.'),
            11: tr('서비스별 잔량을 표시할 위치와 방식을 선택합니다.'),
            12: tr('모드별로 표시할 서비스와 기간을 선택합니다.'),
            13: tr('게이지, 색상, 사용량 기준과 화면 모드를 조정합니다.'),
            14: tr('사용량 상세 화면의 그래프와 시간 형식입니다.'),
        }.get(index, subtitle)
        self._page_title.setText(self.pages[index][1])
        self._page_subtitle.setText(subtitle)

    def settings_tab_changed(self, index):
        self._sync_nav_header(index)
        if index == 6:
            self.diagnostics_page.show()
        if index == 5:
            self.data_page.show_graph(False)
        if index == 4:
            editor = self._display_editor
            if editor is None:
                self.reset_display_editor()
            elif editor.value() == editor.baseline and not getattr(self.search, "jumping", False):
                self.reset_display_editor()
            else:
                editor.preview.refresh()

    def open_settings(self, index=4):
        self.open_tab(index)

    def open_tab(self, index):
        self.navigate(index)
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if index == 0:
            self.usage.refresh_on_window_open()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.bar.compact.capsule_folded:
                self.bar.compact.restore_capsule()
                return
            if 'tray' in self.bar.options.active_modes or 'classic' not in self.bar.options.active_modes:
                self.bar.compact.show_popup()
            else:
                self.bar.show_bar()
        elif reason == QSystemTrayIcon.DoubleClick:
            self.open_tab(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'crumb'):
            compact = event.size().height() < 560
            self.crumb.setVisible(not compact)
            self._page_subtitle.setVisible(not compact)
            pad = 5 if compact else 14
            self.crumb.parentWidget().layout().setContentsMargins(24, pad, 24, pad)

    def closeEvent(self, event):
        if not self.quitting:
            self.bar.show_bar()
            self.hide()
            event.ignore()
        else:
            self.quit()
            event.accept()

    def quit(self):
        self.hotkeys.close()
        self.quitting = True
        self.language_page.updates.cancelled.set()
        self.bar.hide()
        self.bar.compact.shutdown()
        self.usage.shutdown()
        if self._diagnostics_page is not None:
            self._diagnostics_page.shutdown()
        self.timer.stop()
        self.pool.clear()
        self.tray.hide()
        AppLog.end_session()
        QApplication.instance().quit()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if (
            not self.store.blocked
            and len(urls) == 1
            and urls[0].isLocalFile()
            and (Path(urls[0].toLocalFile()).is_file() or Path(urls[0].toLocalFile()).is_dir())
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if (
            not self.store.blocked
            and len(urls) == 1
            and urls[0].isLocalFile()
            and (Path(urls[0].toLocalFile()).is_file() or Path(urls[0].toLocalFile()).is_dir())
        ):
            self.add(path=str(Path(urls[0].toLocalFile())))
