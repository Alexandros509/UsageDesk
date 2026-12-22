"""General settings tab: language, theme, launch at login, updates, reset defaults, debug sim."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .display_editor import NoWheelComboBox, configure_popup
from .i18n import appearance, initialize, language, save_language, tr
from .preferences import DebugSimulationConfig
from .update_ui import UpdatePanel


class LanguagePage(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("pageScrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(14)

        # 1. Language & Theme
        lang_group = QGroupBox(tr("언어 및 설정 창 테마"))
        form = QFormLayout(lang_group)
        form.setSpacing(10)
        self.choice = NoWheelComboBox()
        self.choice.addItem("한국어", "ko")
        self.choice.addItem("English", "en")
        self.choice.setCurrentIndex(self.choice.findData(language()))
        configure_popup(self.choice)
        form.addRow(tr("앱 언어"), self.choice)

        self.appearance = NoWheelComboBox()
        for title, key in [
            (tr("시스템"), "system"),
            (tr("라이트"), "light"),
            (tr("다크"), "dark"),
        ]:
            self.appearance.addItem(title, key)
        self.appearance.setCurrentIndex(self.appearance.findData(appearance()))
        configure_popup(self.appearance)
        form.addRow(tr("앱 테마"), self.appearance)

        note = QLabel(
            tr(
                "적용을 누르면 테마는 즉시 반영되고, 언어를 변경한 경우 앱이 재시작됩니다. "
                "저장된 계정·프로그램·배치·단축키 설정은 유지됩니다."
            )
        )
        note.setProperty("muted", True)
        note.setWordWrap(True)
        form.addRow(note)
        action_row = QHBoxLayout()
        self.status = QLabel("")
        self.status.setProperty("muted", True)
        self.status.setWordWrap(True)
        action_row.addWidget(self.status, 1)
        self.save = QPushButton(tr("적용"))
        self.save.setProperty("variant", "primary")
        self.save.clicked.connect(self.apply)
        action_row.addWidget(self.save)
        form.addRow(action_row)
        layout.addWidget(lang_group)

        # 2. Windows Launch at Login
        startup_group = QGroupBox(tr("시작 옵션"))
        startup_layout = QVBoxLayout(startup_group)
        startup_layout.setSpacing(6)
        self.autostart = QCheckBox(tr("Windows 로그인 시 UsageDesk 자동 실행"))
        autostart_mgr = getattr(self.owner, "autostart", None)
        self.autostart.setChecked(autostart_mgr.is_enabled() if autostart_mgr else False)
        self.autostart.setEnabled(autostart_mgr is not None)
        self.autostart.toggled.connect(self._toggle_autostart)
        self.autostart_status = QLabel("")
        self.autostart_status.setProperty("muted", True)
        self.autostart_status.setWordWrap(True)
        startup_layout.addWidget(self.autostart)
        startup_layout.addWidget(self.autostart_status)
        layout.addWidget(startup_group)

        # 3. Version, Updates & Onboarding
        info_group = QGroupBox(tr("버전 및 업데이트"))
        info_layout = QVBoxLayout(info_group)
        info_layout.setSpacing(8)
        info_layout.addWidget(QLabel(tr("현재 버전: UsageDesk {p0}", p0=__version__)))
        self.update_status = QLabel(tr("GitHub Releases에서 최신 버전을 확인할 수 있습니다."))
        self.update_status.setProperty("muted", True)
        self.update_status.setWordWrap(True)
        info_layout.addWidget(self.update_status)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.check_update_btn = QPushButton(tr("업데이트 확인"))
        if hasattr(self.owner, "check_for_updates"):
            self.check_update_btn.clicked.connect(self.owner.check_for_updates)
        else:
            self.check_update_btn.setEnabled(False)
        self.welcome_btn = QPushButton(tr("시작 안내 다시 열기"))
        if hasattr(self.owner, "open_onboarding"):
            self.welcome_btn.clicked.connect(self.owner.open_onboarding)
        else:
            self.welcome_btn.setEnabled(False)
        btn_row.addWidget(self.check_update_btn)
        btn_row.addWidget(self.welcome_btn)
        btn_row.addStretch()
        info_layout.addLayout(btn_row)
        if hasattr(self.owner, "check_for_updates"):
            self.updates = UpdatePanel(self)
            info_layout.addWidget(self.updates)
        layout.addWidget(info_group)

        # 4. Reset All Defaults
        reset_group = QGroupBox(tr("설정 초기화"))
        reset_layout = QVBoxLayout(reset_group)
        reset_layout.setSpacing(10)
        reset_hint = QLabel(
            tr(
                "바 표시, 데이터·알림, 단축키 설정을 기본값으로 되돌립니다. "
                "연결된 계정과 등록된 프로그램 목록은 유지됩니다."
            )
        )
        reset_hint.setProperty("muted", True)
        reset_hint.setWordWrap(True)
        reset_layout.addWidget(reset_hint)
        reset_row = QHBoxLayout()
        self.reset_btn = QPushButton(tr("모든 설정 기본값으로 복원"))
        self.reset_btn.setProperty("variant", "danger")
        self.reset_btn.clicked.connect(self._reset_defaults)
        reset_row.addWidget(self.reset_btn)
        reset_row.addStretch()
        reset_layout.addLayout(reset_row)
        layout.addWidget(reset_group)

        # 5. Debug simulator (ONLY visible when launched with --debug-ui)
        if getattr(self.owner, "debug_ui", False):
            layout.addWidget(self._build_debug_group())

        layout.addStretch()
        self.language_scroll = scroll
        scroll.setWidget(content)
        root.addWidget(scroll)

    def _toggle_autostart(self, checked: bool) -> None:
        try:
            self.owner.autostart.set_enabled(checked)
            self.autostart_status.setText(
                tr("Windows 로그인 시 자동 실행을 켰습니다.")
                if checked
                else tr("Windows 로그인 시 자동 실행을 껐습니다.")
            )
        except OSError as exc:
            self.autostart.blockSignals(True)
            self.autostart.setChecked(not checked)
            self.autostart.blockSignals(False)
            self.autostart_status.setText(tr("자동 실행 설정 실패: {p0}", p0=exc))

    def _reset_defaults(self) -> None:
        if (
            QMessageBox.question(
                self,
                tr("기본값 복원"),
                tr(
                    "바 표시, 데이터·알림, 단축키 설정을 모두 기본값으로 되돌릴까요?\n"
                    "계정 연결과 등록된 프로그램은 유지됩니다."
                ),
            )
            != QMessageBox.Yes
        ):
            return
        error = self.owner.reset_all_defaults()
        if error:
            self.status.setText(tr("단축키 복원 실패 · {p0}", p0=error))
            return
        self.status.setText(tr("모든 설정을 기본값으로 복원했습니다."))

    def set_update_status(self, message: str) -> None:
        self.update_status.setText(message)

    def _build_debug_group(self) -> QGroupBox:
        group = QGroupBox(tr("디버그 시뮬레이터 (--debug-ui 전용)"))
        vbox = QVBoxLayout(group)
        self.debug_toggle = QCheckBox(tr("시뮬레이션 데이터 사용"))
        vbox.addWidget(self.debug_toggle)

        self._debug_sliders: dict[str, QSlider] = {}
        fields = [
            ("claude_5h", "Claude 5h", 0, 100, 42),
            ("claude_7d", "Claude 7d", 0, 100, 68),
            ("claude_opus", "Claude Opus 7d", 0, 100, 35),
            ("claude_sonnet", "Claude Sonnet 7d", 0, 100, 55),
            ("codex_5h", "Codex 5h", 0, 100, 30),
            ("codex_7d", "Codex 7d", 0, 100, 52),
            ("codex_credits", "Codex Credits", 0, 5000, 2500),
            ("grok_7d", "Grok 7d", 0, 100, 44),
            ("grokbot_7d", "Grok Bot 7d", 0, 100, 38),
            ("antigravity_5h", "Antigravity 5h", 0, 100, 25),
            ("antigravity_7d", "Antigravity 7d", 0, 100, 60),
        ]
        form = QFormLayout()
        for key, label_text, lo, hi, init in fields:
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            slider = QSlider(Qt.Horizontal)
            slider.setRange(lo, hi)
            slider.setValue(init)
            val = QLabel(str(init))
            val.setMinimumWidth(42)
            slider.valueChanged.connect(lambda v, lbl=val: lbl.setText(str(v)))
            slider.valueChanged.connect(self._emit_debug_config)
            row.addWidget(slider, 1)
            row.addWidget(val)
            self._debug_sliders[key] = slider
            form.addRow(label_text, holder)
        vbox.addLayout(form)

        self.debug_update_check = QCheckBox(tr("업데이트 배지 시뮬레이션"))
        self.debug_ann_check = QCheckBox(tr("Codex 리셋 예고 시뮬레이션"))
        self.debug_toggle.toggled.connect(self._emit_debug_config)
        self.debug_update_check.toggled.connect(self._emit_debug_config)
        self.debug_ann_check.toggled.connect(self._emit_debug_config)
        vbox.addWidget(self.debug_update_check)
        vbox.addWidget(self.debug_ann_check)
        return group

    def _emit_debug_config(self, *_) -> None:
        if not hasattr(self, "debug_toggle"):
            return
        cfg = DebugSimulationConfig(
            enabled=self.debug_toggle.isChecked(),
            claude_5h=float(self._debug_sliders["claude_5h"].value()),
            claude_7d=float(self._debug_sliders["claude_7d"].value()),
            claude_opus=float(self._debug_sliders["claude_opus"].value()),
            claude_sonnet=float(self._debug_sliders["claude_sonnet"].value()),
            codex_5h=float(self._debug_sliders["codex_5h"].value()),
            codex_7d=float(self._debug_sliders["codex_7d"].value()),
            codex_credits=float(self._debug_sliders["codex_credits"].value()),
            grok_7d=float(self._debug_sliders["grok_7d"].value()),
            grokbot_7d=float(self._debug_sliders["grokbot_7d"].value()),
            antigravity_5h=float(self._debug_sliders["antigravity_5h"].value()),
            antigravity_7d=float(self._debug_sliders["antigravity_7d"].value()),
            simulate_update=self.debug_update_check.isChecked(),
            simulate_codex_announcement=self.debug_ann_check.isChecked(),
        )
        self.owner.apply_debug_simulation(cfg)

    def apply(self):
        try:
            save_language(
                self.owner.store.directory,
                self.choice.currentData(),
                self.appearance.currentData(),
            )
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        if self.choice.currentData() == language():
            initialize(self.owner.store.directory, QApplication.instance())
            self.owner.theme_buttons[appearance()].setChecked(True)
            self.status.setText(tr("저장했습니다. 설정 창 테마를 적용했습니다."))
            return
        self.save.setEnabled(False)
        self.owner.restart_requested = True
        QTimer.singleShot(0, self.owner.quit)
