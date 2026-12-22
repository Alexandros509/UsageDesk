"""Settings controls and the draft display editor."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListView,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyledItemDelegate,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .appearance import build_window_stylesheet, dark_windows, theme_tokens
from .bar_canvas import BarCanvas
from .display_options import BAR_MODES, DisplayOptions, quota_selected, visible_limits
from .display_preview import DisplayPreview
from .formatting import (
    DEFAULT_ELEMENT_COLORS,
    PROVIDER_NAMES,
)
from .i18n import tr
from .monitors import screen_id, screen_label
from .quota_view import SERVICES, pair_quotas
from .studio import task_cards


def _swatch_icon(hex_color: str) -> QIcon:
    pix = QPixmap(14, 14)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#94a3b8"), 1.0))
    p.setBrush(QColor(hex_color))
    p.drawEllipse(QRectF(1.5, 1.5, 11.0, 11.0))
    p.end()
    return QIcon(pix)


class NoWheelComboBox(QComboBox):
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


def configure_popup(combo):
    # The Windows 11 combo delegate can ignore a styled popup's text palette.
    # Use an ordinary item view/delegate with explicit colors in every system theme.
    view = combo.view() if combo.property("usagedesk_popup") else QListView(combo)
    if not combo.property("usagedesk_popup"):
        view.setItemDelegate(QStyledItemDelegate(view))
    t = theme_tokens(dark_windows())
    palette = view.palette()
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        for role, color in (
            (QPalette.Base, t["surface"]),
            (QPalette.Text, t["text"]),
            (QPalette.Highlight, t["subtle"]),
            (QPalette.HighlightedText, t["text"]),
        ):
            palette.setColor(group, role, QColor(color))
    view.setPalette(palette)
    view.setStyleSheet(
        f"""
        QListView {{
            color: {t["text"]};
            background: {t["surface"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 8px;
            padding: 4px;
            selection-color: {t["text"]};
            selection-background-color: {t["subtle"]};
            outline: 0;
        }}
        QListView::item {{
            min-height: 28px;
            padding: 4px 10px;
            border-radius: 5px;
        }}
        QListView::item:selected {{
            color: {t["text"]};
            background: {t["subtle"]};
        }}
        QListView::item:hover {{
            color: {t["text"]};
            background: {t["subtle"]};
        }}
        """
    )
    if not combo.property("usagedesk_popup"):
        combo.setView(view)
        combo.setProperty("usagedesk_popup", True)


class DisplayDialog(QDialog):
    def __init__(self, parent, options, snapshots, programs=()):
        super().__init__(parent)
        self.setWindowTitle(tr('UsageDesk · 표시 설정'))
        self.resize(520, 620)
        self.refresh_theme()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        display_page = QWidget()
        display_page.setObjectName("displayPage")
        self.display_scroll = QScrollArea()
        self.display_scroll.setWidgetResizable(True)
        self.display_scroll.setWidget(display_page)
        self.tabs.addTab(self.display_scroll, tr('표시'))
        layout = QVBoxLayout(display_page)
        layout.setContentsMargins(0, 8, 8, 8)
        layout.setSpacing(14)
        intro = QLabel(tr('메뉴 바처럼 사용량을 항상 표시합니다.\n떠 있는 모드에서는 왼쪽 손잡이로 위치를 옮길 수 있습니다.'))
        intro.setProperty("muted", True)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        group = QGroupBox(tr('바 모양'))
        form = QFormLayout(group)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.resume_surface = options.resume_surface
        self.resume_modes = options.resume_modes
        self.ribbon_placements = {}
        self.surface_mode = self.combo(form, tr('표시 방식'), [
            (tr('기존 전체 바'), 'classic'),
            (tr('트레이 한 칸 · 클릭하여 전체 보기'), 'tray'),
            (tr('집중 캡슐 · 선택한 서비스'), 'capsule'),
            (tr('플로팅 버튼'), 'orbit'),
            (tr('서비스별 작업 표시줄 버튼'), 'taskbar'),
        ], 'tray' if options.tray_mode else options.surface_mode)
        self.taskbar_enabled = QCheckBox(tr('작업 표시줄에도 표시'))
        self.taskbar_enabled.setChecked('taskbar' in options.active_modes)
        form.addRow(self.taskbar_enabled)
        self.focus = NoWheelComboBox()
        self.focus.addItem(tr('자동'), '')
        for key, snapshot in snapshots.items():
            if key == 'grok':
                continue
            for pair in pair_quotas(key, snapshot, snapshot.limits):
                self.focus.addItem('Grok' if key == 'grokbot' else pair.label, pair.key)
        for service, label in SERVICES.items():
            if service not in snapshots:
                self.focus.addItem(label, service + ':account')
        if options.focus_key and self.focus.findData(options.focus_key) < 0:
            self.focus.addItem(options.focus_key, options.focus_key)
        self.focus.setCurrentIndex(self.focus.findData(options.focus_key))
        form.addRow(tr('집중할 서비스'), self.focus)
        self.resume_taskbar = options.resume_taskbar
        self.focus_key = options.focus_key
        self.theme = self.combo(form, tr('테마'), [
            (tr('컬러 · 반투명'), "translucent"), (tr('컬러 · 배경'), "background"),
            (tr('단색'), "mono"),
        ], options.theme)
        self.size = self.combo(form, tr('크기'), [
            (tr('작게'), "compact"), (tr('기본'), "standard"), (tr('크게'), "prominent"),
        ], options.size)
        self.appearance = self.combo(form, tr('화면 모드'), [
            (tr('앱 테마 따르기'), "system"), (tr('라이트'), "light"), (tr('다크'), "dark"),
        ], options.appearance)
        self.length = self.combo(form, tr('바 길이'), [
            (tr('내용에 맞춤'), "auto"), (tr('넓게 · 최소 800px'), "wide"), (tr('화면 너비'), "full"),
        ], options.length)
        self.bar_placement = options.placement
        self.placement = self.combo(form, tr('배치'), [
            (tr('떠 있는 바 · 드래그로 이동'), "floating"),
            (tr('화면 상단 고정 · 작업 영역 확보'), "top"),
            (tr('화면 하단 고정 · 작업 영역 확보'), "bottom"),
            (tr('트레이 전용 · 바 숨김'), "tray"),
        ], "tray" if options.tray_mode else options.placement)
        def placement_changed():
            selected = self.placement.currentData()
            if selected not in ('tray', 'taskbar'):
                self.bar_placement = selected
            elif selected == 'tray':
                self.surface_mode.setCurrentIndex(self.surface_mode.findData('tray'))
            self.length.setEnabled(selected == "floating" and self.surface_mode.currentData() == 'classic')
        self.placement.currentIndexChanged.connect(placement_changed)
        placement_changed()
        def surface_changed():
            mode = self.surface_mode.currentData()
            visible = mode in ('classic', 'capsule', 'orbit')
            if visible:
                self.resume_surface = mode
                if self.placement.currentData() == 'tray':
                    self.placement.setCurrentIndex(self.placement.findData(self.bar_placement))
            self.taskbar_enabled.setVisible(mode != 'taskbar')
            self.placement.setEnabled(visible and mode != 'orbit')
            self.length.setEnabled(mode == 'classic' and self.placement.currentData() == 'floating')
        self.surface_mode.currentIndexChanged.connect(surface_changed)
        surface_changed()
        hint = QLabel(tr('이중 링: 안쪽 5h · 바깥 주간. 작업 표시줄 모드는 서비스별 창 버튼을 표시합니다.'))
        hint.setWordWrap(True)
        hint.setProperty('muted', True)
        form.addRow(hint)
        self.monitor_mode = self.combo(form, tr('표시 모니터'), [
            (tr('마지막 사용 모니터'), 'last'), (tr('항상 주 모니터'), 'primary'),
            (tr('지정 모니터'), 'selected'),
        ], options.monitor_mode)
        self.monitor_screen = NoWheelComboBox()
        self.monitor_screen.setMinimumContentsLength(18)
        self.monitor_screen.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.saved_monitor = options.monitor_id
        form.addRow(tr('모니터 선택'), self.monitor_screen)
        self.return_to_monitor = QCheckBox(tr('모니터 재연결 시 원래 모니터로 복귀'))
        self.return_to_monitor.setChecked(options.return_to_monitor)
        self.return_to_monitor.setToolTip(tr('끄면 모니터 분리 시 이동한 주 모니터를 새 위치로 기억합니다.'))
        form.addRow(self.return_to_monitor)
        self.monitor_mode.currentIndexChanged.connect(self.update_monitor_controls)
        app = QApplication.instance()
        app.screenAdded.connect(self.update_monitor_choices)
        app.screenRemoved.connect(self.update_monitor_choices)
        app.primaryScreenChanged.connect(self.update_monitor_choices)
        self.update_monitor_choices()
        combo = self.combo(form, tr('배치'), [
            (tr('떠 있는 바 · 드래그로 이동'), 'floating'),
            (tr('위'), 'top'), (tr('아래'), 'bottom')
        ], options.capsule_placement)
        combo.setAccessibleName(tr('집중 캡슐')+' · '+tr('배치'))
        form.setRowVisible(combo, False)
        self.ribbon_placements['capsule'] = combo
        layout.addWidget(group)
        main_form = form
        self.basic = group
        group = QGroupBox(tr('한도와 색상'))
        self.visual = group
        form = QFormLayout(group)
        form.setSpacing(10)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.quota_display = self.combo(form, tr('비율 기준'), [
            (tr('사용량 · 사용한 비율'), "used"), (tr('잔량 · 남은 비율'), "remaining"),
        ], options.quota_display)
        self.reset_display = self.combo(form, tr('초기화까지'), [
            (tr('호버에서만 보기'), "off"), (tr('게이지 아래 · 남은 시간 │ 한도'), "inline"),
        ], options.reset_display)
        self.ring_style = self.combo(form, tr('링 모양'), [
            (tr('주간 4분할 (+ 십자) · 도형 구분'), "split_plus"),
            (tr('주간 4분할 (× 대각) · 도형 구분'), "split_x"),
            (tr('모든 원형 4분할 (+ 십자)'), "all_split_plus"),
            (tr('모든 원형 4분할 (× 대각)'), "all_split_x"),
            (tr('실선 원형 (4분할 없음)'), "solid_weekly"),
            (tr('모두 실선 원형 (단일 도형)'), "all_solid"),
        ], options.ring_style)
        self.ring_color_mode = self.combo(form, tr('링 아이콘 색상'), [
            (tr('사용량 단계별 (안정·주의·위험)'), "severity"),
            (tr('AI 서비스별 고유 색상'), "provider"),
            (tr('한도 종류별 구분 색상 (5h·7d·모델·추가)'), "limit"),
            (tr('단색 (화면 모드 맞춤)'), "mono"),
            (tr('요소별 직접 선택 (사용자 지정)'), "custom"),
        ], options.ring_color_mode)
        self._custom_colors = {
            "5h": options.color_5h,
            "7d": options.color_7d,
            "model": options.color_model,
            "extra": options.color_extra,
        }
        swatch_holder = QWidget()
        swatch_row = QHBoxLayout(swatch_holder)
        swatch_row.setContentsMargins(0, 0, 0, 0)
        swatch_row.setSpacing(6)
        self.color_buttons: dict[str, QPushButton] = {}
        for elem_key, elem_label in (
            ("5h", tr("5시간")),
            ("7d", tr("주간")),
            ("model", tr("모델")),
            ("extra", tr("추가·크레딧")),
        ):
            btn = QPushButton(elem_label)
            btn.setIcon(_swatch_icon(self._custom_colors[elem_key]))
            btn.setToolTip(self._custom_colors[elem_key])
            btn.clicked.connect(
                lambda checked=False, k=elem_key, lbl=elem_label: self._pick_element_color(k, lbl)
            )
            self.color_buttons[elem_key] = btn
            swatch_row.addWidget(btn)
        swatch_row.addStretch()
        form.addRow(tr('요소별 색상'), swatch_holder)
        self.ring_color_mode.currentIndexChanged.connect(self._update_ring_color_controls)
        self._update_ring_color_controls()
        self.provider_names = QCheckBox(tr('AI 서비스 이름 표시'))
        self.provider_names.setChecked(options.provider_names)
        self.provider_names.setToolTip(tr('이름을 숨겨도 서비스 아이콘·게이지·CPU 표시·호버 설명은 유지됩니다.'))
        form.addRow(self.provider_names)
        self.icons = QCheckBox(tr('링 아이콘 표시'))
        self.icons.setChecked(options.icons)
        self.percentages = QCheckBox(tr('퍼센트 표시'))
        self.percentages.setChecked(options.percentages)
        form.addRow(self.icons)
        form.addRow(self.percentages)
        self.cpu_ai = QCheckBox(tr("로컬 AI 앱·CLI CPU 표시"))
        self.cpu_ai.setChecked(options.cpu_ai)
        self.cpu_programs = QCheckBox(tr("프로그램 CPU 표시"))
        self.cpu_programs.setChecked(options.cpu_programs)
        self.cpu_programs.setToolTip(tr("UsageDesk에서 실행하여 추적 가능한 프로세스만 표시합니다. 파일별 CPU는 제공되지 않을 수 있습니다."))
        form.addRow(self.cpu_ai)
        form.addRow(self.cpu_programs)
        layout.addWidget(group)
        limits = QGroupBox(tr('표시할 사용 한도'))
        self.limits_box = limits
        limit_layout = QVBoxLayout(limits)
        self.mode = NoWheelComboBox()
        self.mode.addItem(tr('자동 · 데이터가 있는 모든 한도'), "smart")
        self.mode.addItem(tr('직접 선택'), "custom")
        self.mode.setCurrentIndex(self.mode.findData(options.mode))
        configure_popup(self.mode)
        limit_layout.addWidget(self.mode)
        self.hide_unselected = QCheckBox(tr('선택한 한도가 없는 서비스는 이름·로고도 숨기기'))
        self.hide_unselected.setChecked(options.hide_unselected)
        self.hide_unselected.setToolTip(tr('직접 선택 모드에서 켜면 한도를 모두 해제한 서비스의 이름·아이콘·CPU 영역까지 숨깁니다. 끄면 게이지만 숨깁니다.'))
        limit_layout.addWidget(self.hide_unselected)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        choices = QVBoxLayout(content)
        self.checks = {}
        known = set()
        for provider, snapshot in snapshots.items():
            for quota in snapshot.limits:
                key = f"{provider}/{quota.key}"
                known.add(key)
                known.update(f"{provider}/{old}" for old, new in snapshot.aliases.items()
                             if new == quota.key)
                check = QCheckBox(f"{PROVIDER_NAMES.get(provider, provider.title())} · {quota.label}")
                check.setChecked(quota_selected(snapshot, provider, quota.key, options.selected))
                self.checks[key] = check
                choices.addWidget(check)
                if provider == 'grok':
                    check.hide()
            credits = getattr(snapshot, "codex_credits", None)
            if provider == "codex" and credits is not None and credits.enabled and credits.badge_text is not None:
                key = "codex/codex_credits"
                known.add(key)
                check = QCheckBox(f"{PROVIDER_NAMES.get(provider, provider.title())} · {tr('크레딧')}")
                check.setChecked(quota_selected(snapshot, provider, "codex_credits", options.selected))
                self.checks[key] = check
                choices.addWidget(check)
        # Keep choices for temporarily disconnected accounts.
        self.unavailable = tuple(key for key in options.selected if key not in known)
        if not self.checks:
            choices.addWidget(QLabel(tr('계정 연결 후 조회된 한도를 선택할 수 있습니다.')))
        choices.addStretch()
        scroll.setWidget(content)
        limit_layout.addWidget(scroll)
        self.mode.currentIndexChanged.connect(
            lambda: content.setEnabled(self.mode.currentData() == "custom")
        )
        self.mode.currentIndexChanged.connect(
            lambda: self.hide_unselected.setEnabled(self.mode.currentData() == "custom")
        )
        self.hide_unselected.setEnabled(options.mode == "custom")
        content.setEnabled(options.mode == "custom")
        layout.addWidget(limits, 1)
        limit_note = QLabel(tr('한도가 화면 너비를 넘으면 ‘+N’으로 묶습니다.\n클릭하면 상세 창에서 전체 한도를 확인할 수 있습니다.'))
        limit_note.setWordWrap(True)
        layout.addWidget(limit_note)
        program_page = QWidget()
        program_page.setObjectName("programPage")
        self.tabs.addTab(program_page, tr('바로가기'))
        program_layout = QVBoxLayout(program_page)
        program_note = QLabel(tr('바 오른쪽에 표시할 프로그램을 선택하세요.\n체크는 표시만 바꾸며 프로그램을 실행하지 않습니다.'))
        program_note.setWordWrap(True)
        program_layout.addWidget(program_note)
        program_scroll = QScrollArea()
        program_scroll.setWidgetResizable(True)
        program_content = QWidget()
        program_choices = QVBoxLayout(program_content)
        self.program_checks = {}
        for entry in programs:
            check = QCheckBox(entry.name.replace("&", "&&"))
            check.setToolTip(entry.script_path)
            check.setChecked(entry.id in options.programs)
            self.program_checks[entry.id] = check
            program_choices.addWidget(check)
        self.unavailable_programs = tuple(k for k in options.programs if k not in self.program_checks)
        if not programs:
            empty = QLabel(tr('등록된 바로가기가 없습니다. 바로가기에서 파일, 폴더 또는 웹 링크를 추가하세요.'))
            empty.setWordWrap(True)
            program_choices.addWidget(empty)
        program_choices.addStretch()
        program_scroll.setWidget(program_content)
        program_layout.addWidget(program_scroll, 1)
        program_layout.addWidget(QLabel(tr('모두 해제하면 바의 프로그램 영역을 숨깁니다.')))
        page = QWidget()
        sections = QVBoxLayout(page)

        def section(title):
            group = QGroupBox(title)
            sections.addWidget(group)
            controls = QFormLayout(group)
            controls.setSpacing(10)
            controls.setRowWrapPolicy(QFormLayout.WrapLongRows)
            return controls

        self.mode_names = {'classic': tr('전체 바'),
                           'capsule': tr('집중 캡슐'), 'tray': tr('트레이 한 칸'),
                           'orbit': tr('플로팅 버튼'), 'taskbar': tr('작업 표시줄')}
        modes = section(tr('동시에 표시'))
        self.mode_group = modes.parentWidget()
        self.mode_checks = {}
        mode_grid = QGridLayout()
        for index, (key, title) in enumerate(self.mode_names.items()):
            check = QCheckBox(title)
            check.setChecked(key in options.active_modes)
            self.mode_checks[key] = check
            mode_grid.addWidget(check, index//2, index%2)
        modes.addRow(mode_grid)
        self.mode_checks['taskbar'].toggled.connect(self.taskbar_enabled.setChecked)
        self.taskbar_enabled.toggled.connect(self.mode_checks['taskbar'].setChecked)
        targets = section(tr('서비스 배치'))
        extra_scroll = QScrollArea()
        extra_scroll.setWidgetResizable(True)
        extra_scroll.setWidget(page)
        self.tabs.insertTab(1, extra_scroll, tr('서비스 배치'))
        self.order = list(options.orbit_order)
        self.slots = []
        self.initial_snapshots = snapshots
        self.periods = {tuple(s.split('/')[:2]): int(s[-1]) for s in options.periods}
        self.columns = {mode: {} for mode in self.mode_names}
        self.orbit_checks = self.columns['orbit']
        self.task_checks = self.columns['taskbar']
        grid = QGridLayout()
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(8)
        directions = (tr('위'), tr('오른쪽'), tr('아래'), tr('왼쪽'))
        grid.addWidget(QLabel(tr('서비스')), 0, 0)
        for column, label in enumerate(self.mode_names.values(), 1):
            title = QLabel(label.replace(' ', '\n', 1))
            title.setAlignment(Qt.AlignCenter)
            grid.addWidget(title, 0, column)
        grid.addWidget(QLabel(tr('호 위치')), 0, 6)
        for row, (key, name) in enumerate(SERVICES.items(), 1):
            service = QHBoxLayout()
            if hasattr(parent, 'bar'):
                icon = QLabel()
                icon.setPixmap(parent.bar.service_images[key].scaled(21, 21, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                service.addWidget(icon)
            service.addWidget(QLabel(name))
            service.addStretch()
            grid.addLayout(service, row, 0)
            box = NoWheelComboBox()
            for i, direction in enumerate(directions):
                box.addItem(direction, i)
            box.setCurrentIndex(self.order.index(key))
            box.setAccessibleName(name+' · '+tr('호 위치'))
            configure_popup(box)
            self.slots.append(box)
            grid.addWidget(box, row, 6)
            box.currentIndexChanged.connect(lambda _, b=box: self.swap_slot(b))
            for column, (mode, checks) in enumerate(self.columns.items(), 1):
                check = QCheckBox()
                check.setAccessibleName(name+' · '+self.mode_names[mode])
                selected = options.orbit_services if mode == 'orbit' else options.taskbar_services
                if mode in ('orbit', 'taskbar'):
                    enabled = key in selected or ('auto' in selected and key in snapshots)
                else:
                    mask = options.mask(mode, key)
                    enabled = bool(mask) if mask is not None else (
                        options.mode != 'custom' or any(s.startswith(key+'/') for s in options.selected))
                check.setChecked(enabled)
                checks[key] = check
                check.toggled.connect(lambda on, m=mode, k=key: self.choose_service(m, k, on))
                grid.addWidget(check, row, column, Qt.AlignCenter)
        targets.addRow(grid)
        self.task_auto = QCheckBox(tr('연결된 서비스 자동 선택'))
        self.task_auto.setChecked('auto' in options.taskbar_services)
        for check in self.task_checks.values():
            self.task_auto.toggled.connect(check.setDisabled)
            check.setDisabled(self.task_auto.isChecked())
        targets.addRow(self.task_auto)
        self.period_mode = NoWheelComboBox()
        for key, name in self.mode_names.items():
            self.period_mode.addItem(name, key)
        self.period_mode.setCurrentIndex(self.period_mode.findData('taskbar'))
        self.period_mode.setProperty('mirror', True)
        self.period_mode.currentIndexChanged.connect(self.show_periods)
        targets.addRow(tr('표시할 사용 한도'), self.period_mode)
        self.period_boxes = {}
        periods = QGridLayout()
        for i, (key, name) in enumerate(SERVICES.items()):
            periods.addWidget(QLabel(name), i, 0)
            for j, label in enumerate((tr('5시간'), tr('주간'))):
                check = QCheckBox(label)
                check.setAccessibleName(name+' · '+label)
                check.setProperty('mirror', True)
                self.period_boxes[key, j] = check
                check.clicked.connect(lambda on, k=key, bit=1 << j: self.change_period(k, bit, on))
                periods.addWidget(check, i, j+1)
        targets.addRow(periods)
        self.task_auto.toggled.connect(self.show_periods)
        self.show_periods()
        reset = QPushButton(tr('기본 한도 표시'))
        reset.clicked.connect(self.reset_periods)
        targets.addRow(reset)
        controls = section(tr('플로팅 버튼 위치와 펼침'))
        task_page = QWidget()
        task_scroll = QScrollArea()
        task_scroll.setWidgetResizable(True)
        task_scroll.setWidget(task_page)
        self.tabs.addTab(task_scroll, tr('작업 표시줄'))
        task_layout = QVBoxLayout(task_page)
        task_group = QGroupBox(tr('작업 표시줄'))
        task_layout.addWidget(task_group)
        task_layout.addStretch()
        task = QFormLayout(task_group)
        task.setSpacing(12)
        task.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.taskbar_style = self.combo(task, tr('표시 방식'), [
            (tr('Windows 기본 버튼'), 'native'), (tr('트레이 왼쪽 밀착'), 'dock')], options.taskbar_style)
        task_hint = QLabel()
        task_hint.setWordWrap(True)
        task.addRow(task_hint)
        def pixels(label, values, current):
            return self.combo(task, label, [(f'{n} px', n) for n in values], current)
        self.dock_size = pixels(tr('아이콘 크기'), (24, 28, 30, 34), options.dock_size)
        self.dock_gap = pixels(tr('아이콘 사이'), (2, 4, 6, 10), options.dock_gap)
        self.dock_margin = pixels(tr('트레이 간격'), (0, 4, 8, 16, 24), options.dock_margin)
        self.dock_shrink = self.combo(task, tr('공간 부족 시'), [
            (tr('표시줄 바로 위'), False), (tr('아이콘 축소 후 위로'), True)], options.dock_shrink)
        self.dock_hide = QCheckBox(tr('작업 표시줄 자동 숨김 연동'))
        self.dock_hide.setChecked(options.dock_hide)
        self.dock_fullscreen = QCheckBox(tr('전체 화면에서 숨기기'))
        self.dock_fullscreen.setChecked(options.dock_fullscreen)
        task.addRow(self.dock_hide)
        task.addRow(self.dock_fullscreen)
        def style_changed():
            dock = self.taskbar_style.currentData() == 'dock'
            for field in (self.dock_size, self.dock_gap, self.dock_margin, self.dock_shrink,
                          self.dock_hide, self.dock_fullscreen):
                task.setRowVisible(field, dock)
            task_hint.setText(tr('주 화면의 트레이 왼쪽에 별도 창으로 표시합니다. 공간이 부족하면 작업 표시줄 위로 이동합니다.')
                              if dock else tr('작업 표시줄 아이콘의 순서는 Windows에서 직접 드래그해 바꿉니다. 위·오른쪽·아래·왼쪽은 플로팅 버튼에만 적용됩니다.'))
        self.taskbar_style.currentIndexChanged.connect(style_changed)
        style_changed()
        self.task_switch = QCheckBox(tr('작업 표시줄 사용'))
        task.insertRow(0, self.task_switch)
        self.task_switch.toggled.connect(self.taskbar_enabled.setChecked)
        self.task_parts = (task_layout, task_group, task_hint)
        self.intro = intro
        self.limit_note = limit_note
        self.targets, self.orbit_controls = targets.parentWidget(), controls.parentWidget()
        self.taskbar_enabled.toggled.connect(self.task_switch.setChecked)
        layouts = [(tr('가로'), 'horizontal'), (tr('세로'), 'vertical'), (tr('부채꼴'), 'fan')]
        self.orbit_layout = self.combo(controls, tr('펼침 방향'), [(tr('자동'), 'auto'), *layouts], options.orbit_layout)
        self.number_checks = {}
        row = QHBoxLayout()
        for name, key in layouts:
            check = QCheckBox(name)
            check.setChecked(key in options.orbit_numbers)
            self.number_checks[key] = check
            row.addWidget(check)
        controls.addRow(tr('숫자 항상 표시'), row)
        self.hover = QCheckBox(tr('버튼 중앙에 올리면 전체, 호에 올리면 해당 서비스 미리보기'))
        self.hover.setChecked(options.orbit_hover)
        controls.addRow(self.hover)
        note = QLabel(tr('Gemini는 Antigravity의 Gemini 한도, Grok은 Cursor 주간 한도를 표시합니다.'))
        note.setWordWrap(True)
        targets.addRow(note)
        sections.addStretch()

        def sync_sections():
            if hasattr(self, 'mode_bar'):
                return
            mode = self.surface_mode.currentData()
            main_form.setRowVisible(self.focus, mode == 'capsule' or getattr(self, 'view', '') == 'capsule')
            classic = mode == 'classic'
            for widget in (self.length, self.size):
                main_form.setRowVisible(widget, classic)
            for widget in (self.reset_display, self.ring_style, self.icons,
                           self.percentages, self.cpu_ai, self.cpu_programs):
                form.setRowVisible(widget, classic)
            for widget in (self.placement, self.monitor_mode, self.monitor_screen, self.return_to_monitor):
                main_form.setRowVisible(widget, mode in ('classic', 'capsule'))
            form.setRowVisible(self.provider_names, mode in ('classic', 'capsule'))
            limits.setVisible(mode not in ('orbit', 'taskbar'))
            limit_note.setVisible(mode not in ('orbit', 'taskbar'))
            self.tabs.setTabEnabled(2, classic)
            self.task_switch.setEnabled(hasattr(self, 'mode_bar') or mode != 'taskbar')
            self.task_switch.blockSignals(True)
            self.task_switch.setChecked(self.taskbar_enabled.isChecked() or (mode == 'taskbar' and not hasattr(self, 'mode_bar')))
            self.task_switch.blockSignals(False)
        self.surface_mode.currentIndexChanged.connect(sync_sections)
        self.taskbar_enabled.toggled.connect(sync_sections)
        sync_sections()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(tr('저장'))
        buttons.button(QDialogButtonBox.Save).setObjectName("saveDisplay")
        buttons.button(QDialogButtonBox.Cancel).setText(tr('취소'))
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        self.pending = QLabel()
        self.pending.setProperty('muted', True)
        buttons.setLayoutDirection(Qt.RightToLeft)
        actions = QHBoxLayout()
        actions.addWidget(self.pending, 1)
        actions.addWidget(buttons)
        root.addLayout(actions)

    def refresh_theme(self, *_):
        dark = dark_windows()
        t = theme_tokens(dark)
        palette = QPalette()
        for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
            for role, color in (
                (QPalette.Window, t["bg"]),
                (QPalette.WindowText, t["text"]),
                (QPalette.Base, t["surface"]),
                (QPalette.AlternateBase, t["subtle"]),
                (QPalette.Text, t["text"]),
                (QPalette.Button, t["surface"]),
                (QPalette.ButtonText, t["text"]),
                (QPalette.Highlight, t["accent"]),
                (QPalette.HighlightedText, "#ffffff"),
                (QPalette.PlaceholderText, t["muted"]),
            ):
                palette.setColor(group, role, QColor(color))
        self.setPalette(palette)
        self.setStyleSheet(build_window_stylesheet(dark))
        for combo in self.findChildren(QComboBox):
            configure_popup(combo)

    def combo(self, layout, title, items, selected):
        combo = NoWheelComboBox()
        for label, value in items:
            combo.addItem(label, value)
        combo.setCurrentIndex(combo.findData(selected))
        configure_popup(combo)
        layout.addRow(title, combo)
        return combo

    def choose_service(self, mode, key, enabled):
        if mode not in ('taskbar', 'orbit') or enabled:
            self.periods[mode, key] = (2 if key == 'grokbot' else 3) if enabled else 0
        self.period_mode.setCurrentIndex(self.period_mode.findData(mode))
        self.show_periods()
        if hasattr(self, 'preview') and getattr(self, 'view', '') == 'services':
            self.preview.follow_mode(mode)

    def period_mask(self, mode, key):
        default = 2 if key == 'grokbot' else 3
        if (mode, key) in self.periods:
            return self.periods[mode, key]
        if mode in ('taskbar', 'orbit') or self.mode.currentData() == 'smart':
            return default
        selected = {k for k, c in self.checks.items() if c.isChecked()} | set(self.unavailable)
        snapshot = self.initial_snapshots.get(key)
        if snapshot:
            return sum(bit for bit, seconds in ((1, 18000), (2, 604800))
                       if any(q.window_seconds == seconds and quota_selected(snapshot, key, q.key, selected)
                              for q in snapshot.limits)) & default
        return sum(bit for bit, period in ((1, 'five_hour'), (2, 'seven_day'))
                   if f'{key}/{period}' in selected) or default

    def show_periods(self, *_):
        mode = self.period_mode.currentData()
        for (key, j), box in self.period_boxes.items():
            active = self.columns[mode][key].isChecked()
            mask = self.period_mask(mode, key)
            box.setChecked(active and bool(mask & (1 << j)))
            box.setEnabled(active and not (key == 'grokbot' and not j)
                           and not (mode == 'taskbar' and self.task_auto.isChecked()))

    def change_period(self, key, bit, on):
        mode = self.period_mode.currentData()
        mask = self.period_mask(mode, key)
        mask = mask | bit if on else mask & ~bit
        if not mask:
            if QMessageBox.question(self, tr('표시 항목'), tr('이 모드에서 이 서비스를 숨길까요?'),
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self.show_periods()
                return
            if mode == 'taskbar':
                self.task_auto.setChecked(False)
            self.columns[mode][key].setChecked(False)
        else:
            self.periods[mode, key] = mask
        self.show_periods()
        if hasattr(self, 'preview'):
            self.preview.follow_mode(mode)

    def reset_periods(self):
        mode = self.period_mode.currentData()
        for key, box in self.columns[mode].items():
            if box.isEnabled():
                box.setChecked(True)
            self.periods[mode, key] = 2 if key == 'grokbot' else 3
        self.show_periods()
        if hasattr(self, 'preview'):
            self.preview.follow_mode(mode)

    def swap_slot(self, box):
        key = tuple(SERVICES)[self.slots.index(box)]
        if hasattr(self, 'preview'):
            self.preview.follow_mode('orbit')
        i, j = self.order.index(key), box.currentIndex()
        self.order[i], self.order[j] = self.order[j], self.order[i]
        other = self.slots[tuple(SERVICES).index(self.order[i])]
        other.blockSignals(True)
        other.setCurrentIndex(i)
        other.blockSignals(False)

    def validate(self):
        active = self.value().active_modes
        if 'orbit' in active and not any(c.isChecked() for c in self.orbit_checks.values()):
            QMessageBox.warning(self, tr('표시 항목'), tr('플로팅 버튼에 표시할 서비스를 선택하세요.'))
            return
        if ('taskbar' in active
                and not self.task_auto.isChecked() and not any(c.isChecked() for c in self.task_checks.values())):
            QMessageBox.warning(self, tr('표시 항목'), tr('작업 표시줄에 표시할 서비스를 선택하세요.'))
            return
        if not self.icons.isChecked() and not self.percentages.isChecked():
            QMessageBox.warning(self, tr('표시 항목'), tr('링 아이콘 또는 퍼센트 중 하나를 선택하세요.'))
            return
        draft = self.value()
        empty = draft.mode == 'custom' and not draft.selected and not draft.hide_unselected
        if empty and any(m in active and not any(draft.mask(m, k) for k in SERVICES)
                         for m in ('classic', 'capsule', 'tray')):
            if QMessageBox.question(self, tr('표시 항목'), tr('선택한 한도가 없습니다. 자동 표시로 전환할까요?'),
                                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            self.mode.setCurrentIndex(0)
        self.accept()

    def update_monitor_choices(self, *_):
        selected = self.monitor_screen.currentData() or self.saved_monitor
        self.monitor_screen.clear()
        app = QApplication.instance()
        for screen in app.screens():
            self.monitor_screen.addItem(screen_label(screen, app.primaryScreen()), screen_id(screen))
        if selected and self.monitor_screen.findData(selected) < 0:
            self.monitor_screen.addItem(tr('저장된 모니터 · 연결 안 됨'), selected)
        index = self.monitor_screen.findData(selected)
        self.monitor_screen.setCurrentIndex(max(0, index))
        configure_popup(self.monitor_screen)
        self.update_monitor_controls()

    def update_monitor_controls(self, *_):
        self.monitor_screen.setEnabled(self.monitor_mode.currentData() == 'selected')
        self.return_to_monitor.setEnabled(self.monitor_mode.currentData() != 'primary')

    def set_monitor_options(self, options):
        # A quick monitor move must not discard other unsaved display preferences.
        self.saved_monitor = options.monitor_id
        self.monitor_screen.clear()
        self.monitor_mode.setCurrentIndex(self.monitor_mode.findData(options.monitor_mode))
        self.return_to_monitor.setChecked(options.return_to_monitor)
        self.update_monitor_choices()

    def _update_ring_color_controls(self, *_):
        custom = self.ring_color_mode.currentData() == "custom"
        for btn in self.color_buttons.values():
            btn.setEnabled(custom)

    def _pick_element_color(self, key: str, label: str) -> None:
        initial = QColor(self._custom_colors.get(key, DEFAULT_ELEMENT_COLORS[key]))
        chosen = QColorDialog.getColor(initial, self, tr("링 색상 선택 · {p0}", p0=label))
        if not chosen.isValid():
            return
        hex_val = chosen.name().lower()
        self._custom_colors[key] = hex_val
        btn = self.color_buttons[key]
        btn.setIcon(_swatch_icon(hex_val))
        btn.setToolTip(hex_val)

    def value(self):
        mode = self.surface_mode.currentData()
        enabled = None
        if hasattr(self, 'mode_bar'):
            enabled = tuple(k for k in BAR_MODES if self.mode_checks[k].isChecked())
            if enabled and mode not in enabled:
                mode = enabled[0]
        return DisplayOptions(
            periods=tuple(f'{m}/{k}/{v}' for (m, k), v in sorted(self.periods.items())),
            size=self.size.currentData(), theme=self.theme.currentData(),
            appearance=self.appearance.currentData(), icons=self.icons.isChecked(),
            percentages=self.percentages.isChecked(), mode=self.mode.currentData(),
            selected=tuple(k for k, c in self.checks.items() if c.isChecked()) + self.unavailable,
            programs=tuple(k for k, c in self.program_checks.items() if c.isChecked())
            + self.unavailable_programs,
            length=self.length.currentData(), placement=self.bar_placement,
            tray_mode=mode == 'tray' and enabled in (None, ('tray',)),
            hide_unselected=self.hide_unselected.isChecked(),
            cpu_ai=self.cpu_ai.isChecked(), cpu_programs=self.cpu_programs.isChecked(),
            quota_display=self.quota_display.currentData(),
            reset_display=self.reset_display.currentData(),
            monitor_mode=self.monitor_mode.currentData(),
            monitor_id=(self.monitor_screen.currentData() or '')
            if self.monitor_mode.currentData() == 'selected' else self.saved_monitor,
            return_to_monitor=self.return_to_monitor.isChecked(),
            provider_names=self.provider_names.isChecked(),
            ring_style=self.ring_style.currentData() or "split_plus",
            ring_color_mode=self.ring_color_mode.currentData() or "severity",
            color_5h=self._custom_colors["5h"],
            color_7d=self._custom_colors["7d"],
            color_model=self._custom_colors["model"],
            color_extra=self._custom_colors["extra"],
            surface_mode=mode, enabled_modes=enabled, resume_modes=self.resume_modes,
            capsule_placement=self.ribbon_placements['capsule'].currentData(),
            resume_surface=self.resume_surface,
            resume_taskbar=self.resume_taskbar,
            focus_key=self.focus.currentData(),
            orbit_order=tuple(self.order),
            orbit_services=tuple(k for k, c in self.orbit_checks.items() if c.isChecked()),
            taskbar_services=(('auto',) if self.task_auto.isChecked() else
                              tuple(k for k, c in self.task_checks.items() if c.isChecked())),
            taskbar_enabled=self.taskbar_enabled.isChecked() and mode != 'taskbar',
            orbit_layout=self.orbit_layout.currentData(),
            orbit_numbers=tuple(k for k, c in self.number_checks.items() if c.isChecked()),
            orbit_hover=self.hover.isChecked(),
            taskbar_style=self.taskbar_style.currentData(), dock_size=self.dock_size.currentData(),
            dock_gap=self.dock_gap.currentData(), dock_margin=self.dock_margin.currentData(),
            dock_shrink=self.dock_shrink.currentData(), dock_hide=self.dock_hide.isChecked(),
            dock_fullscreen=self.dock_fullscreen.isChecked(),
        )


class DisplayEditor(DisplayDialog):
    """The same tested display controls embedded in the single management window."""
    def __init__(self, owner):
        super().__init__(owner, owner.bar.options, owner.usage.snapshots, owner.entries)
        self.owner = owner
        self.setWindowFlags(Qt.Widget)
        self.tabs.setTabText(2, tr("바로가기"))
        self.tabs.tabBar().hide()
        self.limits_box.setTitle(tr('세부 한도 · 기존 선택'))
        self.local_periods = {}
        self.local_groups = {}
        for index, page in ((0, self.display_scroll), (1, self.tabs.widget(1)), (3, self.tabs.widget(3))):
            parent = page.widget().layout()
            group = QGroupBox(tr('표시할 사용 한도'))
            grid = QGridLayout(group)
            parent.insertWidget(1 if index == 0 else parent.count()-1, group)
            self.local_groups[index] = group
            for row, (key, name) in enumerate(SERVICES.items()):
                for j, label in enumerate((name, tr('5시간'), tr('주간'))):
                    box = QCheckBox(label)
                    box.setProperty('mirror', True)
                    box.setAccessibleName(name+' · '+label)
                    self.local_periods[index, key, j] = box
                    box.clicked.connect(lambda on, k=key, col=j: self.local_change(k, col, on))
                    grid.addWidget(box, row, j)
        self.folds = []
        self.restoring = False
        for section in self.tabs.findChildren(QGroupBox):
            if not section.title() or section is self.task_parts[1]:
                continue
            parent_layout = section.parentWidget().layout()
            if not isinstance(parent_layout, QVBoxLayout):
                continue
            title = section.title()
            section.setTitle('')
            section.setStyleSheet('QGroupBox {margin-top:0;padding:6px 10px;}')
            toggle = QPushButton()
            toggle.setObjectName('foldSection')
            self.folds.append(toggle)
            toggle.setContextMenuPolicy(Qt.CustomContextMenu)
            toggle.customContextMenuRequested.connect(lambda pos, b=toggle: owner.section_menu(
                b, pos, [t for t in self.folds if t.isVisible()]))
            toggle.setCheckable(True)
            toggle.setChecked(True)
            toggle.setAccessibleName(title)
            toggle.setCursor(Qt.PointingHandCursor)
            def fold(expanded, card=section, button=toggle, label=title):
                button.setText(('-    ' if expanded else '+    ') + label)
                card.setVisible(expanded)
                if not self.restoring and hasattr(self, 'view'):
                    self.owner.view_state.setValue(f'fold/{self.view}/{self.folds.index(button)}', expanded)
            toggle.toggled.connect(fold)
            toggle.setText('-    ' + title)
            parent_layout.insertWidget(parent_layout.indexOf(section), toggle)
            section.fold_button = toggle
        self.limits_box.fold_button.setVisible(not self.limits_box.isHidden())
        self.surface_mode.currentIndexChanged.connect(self.sync_folds)
        task_cards(self, owner, *self.task_parts)
        self.open_programs = QPushButton(tr('바에 표시할 바로가기'))
        self.open_programs.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        self.display_scroll.widget().layout().addWidget(self.open_programs)
        back = QPushButton(tr('전체 바'))
        back.clicked.connect(lambda: self.go('classic'))
        self.tabs.widget(2).layout().insertWidget(0, back)
        self.mode_bar = QWidget()
        panel = QVBoxLayout(self.mode_bar)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(4)
        row = QHBoxLayout()
        panel.addLayout(row)
        self.mode_count = QLabel()
        row.addWidget(self.mode_count)
        row.addStretch()
        self.mode_grid = QGridLayout()
        self.mode_grid.setVerticalSpacing(2)
        self.mode_grid.setHorizontalSpacing(8)
        panel.addLayout(self.mode_grid)
        self.mode_columns = 0
        self.arrange_modes()
        self.enable_all = QPushButton(tr('다섯 모드 모두 켜기'))
        self.enable_all.clicked.connect(self.enable_every_mode)
        row.addWidget(self.enable_all)
        self.default_label = QLabel(tr('기본 모드'))
        row.addWidget(self.default_label)
        self.default_choice = NoWheelComboBox()
        for key, name in self.mode_names.items():
            self.default_choice.addItem(name, key)
        self.default_choice.setAccessibleName(tr('기본 모드'))
        self.default_choice.setToolTip(tr('다른 표시를 유지하고 기본으로 선택합니다.'))
        self.default_choice.currentIndexChanged.connect(self.set_default)
        row.addWidget(self.default_choice)
        self.mode_bar.setMinimumHeight(32)
        self.layout().insertWidget(0, self.mode_bar)
        for check in self.mode_checks.values():
            check.toggled.connect(self.update_activation)
        self.surface_mode.currentIndexChanged.connect(
            lambda: self.mode_checks[self.surface_mode.currentData()].setChecked(True))
        self.task_switch.setEnabled(True)
        self.surface_mode.setAccessibleName(tr('기본 표시 방식'))
        self.taskbar_enabled.setProperty('mirror', True)
        self.task_switch.setProperty('mirror', True)
        self.surface_mode.currentIndexChanged.connect(self.update_activation)
        self.surface_mode.currentIndexChanged.connect(self.reveal_mode)
        self.surface_mode.currentIndexChanged.connect(lambda: self.basic.layout().setRowVisible(self.taskbar_enabled, False))
        self.baseline = self.value()
        self._last_saved = None
        self.preview = DisplayPreview(self, owner, BarCanvas, visible_limits)
        for key, check in self.checks.items():
            check.clicked.connect(lambda _, k=key: self.sync_advanced(k.split('/')[0]))
        self.mode.activated.connect(lambda: [self.sync_advanced(k) for k in SERVICES])
        self.layout().removeWidget(self.tabs)
        self.workspace = QHBoxLayout()
        self.workspace.addWidget(self.tabs, 11)
        self.workspace.addWidget(self.preview, 10)
        self.layout().insertLayout(1, self.workspace, 1)
        self.arrange_workspace()
        self.tabs.currentChanged.connect(self.preview.refresh)
        for combo in self.tabs.findChildren(QComboBox):
            combo.currentIndexChanged.connect(self.preview.refresh)
        for check in [*self.tabs.findChildren(QCheckBox), *self.mode_checks.values()]:
            check.toggled.connect(self.preview.refresh)
        for button in self.color_buttons.values():
            button.clicked.connect(self.preview.refresh)
        owner.usage.changed.connect(self.preview.refresh_data)
        self.preview.refresh()
        for scroll in (self.display_scroll, self.tabs.widget(1), self.tabs.widget(3)):
            scroll.verticalScrollBar().valueChanged.connect(lambda value, s=scroll: self.remember_scroll(s, value))

    def remember_scroll(self, scroll, value):
        if not self.restoring and scroll.isVisible() and hasattr(self, 'view'):
            self.owner.view_state.setValue('scroll/'+self.view, value)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'mode_columns'):
            self.arrange_modes()
        if hasattr(self, 'workspace'):
            self.arrange_workspace()

    def arrange_workspace(self):
        self.wide = self.width() >= 1060
        self.workspace.setDirection(QHBoxLayout.LeftToRight if self.wide else QHBoxLayout.BottomToTop)
        self.workspace.setStretch(1, 10 if self.wide else 0)

    def arrange_modes(self):
        widths = [c.sizeHint().width() for c in self.mode_checks.values()]
        available = self.width() - self.layout().contentsMargins().left() - self.layout().contentsMargins().right()
        for columns in (len(widths), 3, 2):
            needed = sum(max(widths[i::columns]) for i in range(columns)) + 8 * (columns - 1)
            if needed <= available:
                break
        if columns != self.mode_columns:
            self.mode_columns = columns
            for i, check in enumerate(self.mode_checks.values()):
                self.mode_grid.removeWidget(check)
                self.mode_grid.addWidget(check, i // columns, i % columns)

    def reveal_mode(self):
        if getattr(self, 'view', '') in ('classic', 'capsule', 'tray'):
            mode = self.surface_mode.currentData()
            index = next(i for i, (key, _) in self.owner.pages.items() if key == mode)
            self.owner.navigate(index)

    def sync_advanced(self, key):
        if key not in SERVICES:
            return
        self.periods.pop(('classic', key), None)
        box = self.columns['classic'][key]
        box.blockSignals(True)
        box.setChecked(self.mode.currentData() == 'smart' or any(
            k.startswith(key + '/') and c.isChecked() for k, c in self.checks.items()))
        box.blockSignals(False)
        self.preview.refresh()

    def local_change(self, key, col, on):
        if col == 0:
            self.columns[self.view][key].setChecked(on)
        else:
            self.period_mode.setCurrentIndex(self.period_mode.findData(self.view))
            self.change_period(key, 1 << (col-1), on)
        self.sync_local()

    def sync_local(self):
        mode = getattr(self, 'view', '')
        if mode not in self.columns:
            return
        index = self.tabs.currentIndex()
        if index not in self.local_groups:
            return
        for key in SERVICES:
            active = self.columns[mode][key].isChecked()
            mask = self.period_mask(mode, key)
            for col in range(3):
                box = self.local_periods[index, key, col]
                box.blockSignals(True)
                box.setChecked(active and (not col or bool(mask & (1 << (col-1)))))
                box.setEnabled(not (mode == 'taskbar' and self.task_auto.isChecked())
                               and (not col or active) and not (key == 'grokbot' and col == 1))
                box.blockSignals(False)

    def enable_every_mode(self):
        for box in self.mode_checks.values():
            box.setChecked(True)
        self.preview.select_mode('all')

    def set_default(self):
        key = self.default_choice.currentData()
        self.mode_checks[key].setChecked(True)
        self.surface_mode.setCurrentIndex(self.surface_mode.findData(key))

    def update_activation(self):
        mode = getattr(self, 'view', '')
        count = sum(c.isChecked() for c in self.mode_checks.values())
        self.mode_count.setText(tr('동시에 표시') + f"  {count}/{len(self.mode_checks)}")
        self.mode_bar.setVisible(mode != 'colors')
        self.enable_all.setEnabled(count < len(self.mode_checks))
        for widget in (self.enable_all, self.default_label, self.default_choice):
            widget.setVisible(mode == 'services')
        self.default_choice.blockSignals(True)
        self.default_choice.setCurrentIndex(self.default_choice.findData(self.value().surface_mode))
        self.default_choice.blockSignals(False)
        if mode in self.mode_checks:
            self.current_check = self.mode_checks[mode]

    def go(self, key):
        self.restoring = True
        self.view = key
        if key == 'services':
            self.preview.select_mode('all')
        elif key == 'colors':
            self.preview.select_mode('classic')
        for i, button in enumerate(self.folds):
            button.setChecked(self.owner.view_state.value(f'fold/{key}/{i}', True, type=bool))
        self.tabs.setCurrentIndex({'taskbar': 3, 'services': 1, 'orbit': 1}.get(key, 0))
        self.update_activation()
        self.intro.hide()
        self.basic.layout().setRowVisible(self.surface_mode, False)
        for name, combo in self.ribbon_placements.items():
            self.basic.layout().setRowVisible(combo, name == key)
        self.placement.setEnabled(key == 'classic')
        self.length.setEnabled(self.bar_placement == 'floating')
        self.tabs.setTabEnabled(2, True)
        self.basic.layout().setRowVisible(self.taskbar_enabled, False)
        for field in (self.size, self.length):
            self.basic.layout().setRowVisible(field, key == 'classic')
        for field in (self.placement, self.monitor_mode, self.monitor_screen, self.return_to_monitor):
            self.basic.layout().setRowVisible(field, key == 'classic')
        for field in (self.reset_display, self.ring_style, self.icons, self.percentages, self.cpu_ai, self.cpu_programs):
            self.visual.layout().setRowVisible(field, key == 'classic' or key == 'colors' and field == self.ring_style)
        self.visual.layout().setRowVisible(self.provider_names, key in ('classic', 'capsule'))
        self.open_programs.setVisible(key == 'classic')
        self.tabs.setTabEnabled(2, True)
        for section, visible in (
            (self.basic, True),
            (self.visual, key in ('colors', 'classic', 'capsule')),
            (self.mode_group, False),
            (self.targets, key == 'services'),
            (self.orbit_controls, key == 'orbit'),
        ):
            section.fold_button.setVisible(visible)
            section.setVisible(visible and section.fold_button.isChecked())
        for index, group in self.local_groups.items():
            visible = self.tabs.currentIndex() == index and key in self.columns
            group.fold_button.setVisible(visible)
            group.setVisible(visible and group.fold_button.isChecked())
        self.sync_local()
        self.sync_folds()
        self.basic.layout().setRowVisible(self.focus, key == 'capsule')
        self.open_programs.setEnabled(True)
        for field in (self.theme, self.appearance):
            self.basic.layout().setRowVisible(field, key != 'tray')
        def restore():
            if key == self.view:
                scroll = self.tabs.currentWidget()
                if isinstance(scroll, QScrollArea) and not searching:
                    scroll.verticalScrollBar().setValue(self.owner.view_state.value('scroll/'+key, 0, type=int))
                self.restoring = False
        searching = getattr(self.owner.search, 'jumping', False)
        QTimer.singleShot(0, self, restore)
        self.preview.refresh()

    def sync_folds(self):
        show = getattr(self, 'view', 'classic') == 'classic'
        self.limit_note.setVisible(show)
        self.limits_box.fold_button.setVisible(show)
        self.limits_box.setVisible(show and self.limits_box.fold_button.isChecked())

    def accept(self):
        options = self.value()
        # The first show may resolve a missing monitor ID while applying the draft.
        unchanged = options == self.baseline and self._last_saved == self.owner.bar.options
        if unchanged or self.owner.bar.apply_options(options, self):
            self.baseline = options
            self._last_saved = self.owner.bar.options
            self.owner.search.capture(4)
            self.owner.statusBar().showMessage(tr("표시 설정을 저장했습니다."))

    def reject(self):
        self.owner.reset_display_editor()
