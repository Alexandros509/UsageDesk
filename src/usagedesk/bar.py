"""A compact Windows companion bar. It does not modify the Explorer taskbar."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListView,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyledItemDelegate,
    QTabWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .appbar import TopDock
from .appearance import build_window_stylesheet, dark_windows, theme_tokens
from .compact import BAR_MODES, SERVICES, CompactSurfaces
from .domain import QuotaLimit
from .formatting import (
    DEFAULT_ELEMENT_COLORS,
    PROVIDER_NAMES,
    RING_COLOR_MODES,
    RING_STYLES,
    SPRING_DURATION,
    STATUS_PAGE_URLS,
    exhausted_weekly,
    fill_range,
    format_clock_time,
    interpolate_fill,
    percentage_text,
    quota_caption,
    resolve_gauge_shape,
    resolve_limit_color_hex,
    spring_progress,
    weekly_explanation,
)
from .formatting import display_percent as display_percent
from .formatting import reset_countdown as reset_countdown
from .formatting import short_label as short_label
from .i18n import tr
from .monitors import choose_screen, screen_at, screen_id, screen_label
from .shapes import paint_quota_gauge

WM_POWERBROADCAST = 0x0218
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012


def service_icon(provider):
    """Render the reference's familiar brand mark on a compact rounded tile."""
    filename = {"claude": "claude.svg", "codex": "openai.svg", "grok": "grok.svg", 'grokbot': 'grokbot.svg',
                'antigravity': 'antigravity.svg'}[provider]
    svg = (Path(__file__).parent / "assets" / filename).read_bytes()
    renderer = QSvgRenderer(svg.replace(b"currentColor", b"#ffffff"))
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor({"claude": "#d97757", "codex": "#233c3f", "grok": "#111111", 'grokbot': '#303747',
                            'antigravity': '#1c3255'}[provider]))
    painter.drawRoundedRect(QRectF(0, 0, 96, 96), 20, 20)
    renderer.render(painter, QRectF(14, 14, 68, 68))
    painter.end()
    return pixmap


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


def _valid_hex(value, default: str) -> str:
    if (
        isinstance(value, str)
        and len(value) == 7
        and value.startswith("#")
        and all(c in "0123456789abcdefABCDEF" for c in value[1:])
    ):
        return value.lower()
    return default


@dataclass(frozen=True)
class DisplayOptions:
    size: str = "standard"
    theme: str = "translucent"
    appearance: str = "system"
    icons: bool = True
    percentages: bool = True
    mode: str = "smart"
    selected: tuple[str, ...] = ()
    programs: tuple[str, ...] = ()
    length: str = "auto"
    placement: str = "floating"
    quota_display: str = "used"
    reset_display: str = "off"
    tray_mode: bool = False
    hide_unselected: bool = False
    cpu_ai: bool = False
    cpu_programs: bool = False
    monitor_mode: str = 'last'
    monitor_id: str = ''
    return_to_monitor: bool = True
    provider_names: bool = True
    ring_style: str = "split_plus"
    ring_color_mode: str = "severity"
    color_5h: str = DEFAULT_ELEMENT_COLORS["5h"]
    color_7d: str = DEFAULT_ELEMENT_COLORS["7d"]
    color_model: str = DEFAULT_ELEMENT_COLORS["model"]
    color_extra: str = DEFAULT_ELEMENT_COLORS["extra"]
    surface_mode: str = 'classic'
    resume_surface: str = 'classic'
    focus_key: str = ''
    orbit_order: tuple = tuple(SERVICES)
    orbit_services: tuple = tuple(SERVICES)
    taskbar_services: tuple = ('auto',)
    taskbar_enabled: bool = False
    resume_taskbar: bool = False
    orbit_hover: bool = True
    orbit_layout: str = 'auto'
    orbit_numbers: tuple = ('horizontal', 'vertical')


class DisplayStore:
    def __init__(self, directory):
        self.settings = QSettings(str(directory / "display.ini"), QSettings.IniFormat)

    def load(self):
        def choice(key, allowed, default):
            value = self.settings.value(key, default)
            return value if value in allowed else default

        def boolean(key, default="true"):
            return str(self.settings.value(key, default)).lower() == "true"

        icons, percentages = boolean("icons"), boolean("percentages")
        def selection(key):
            values = self.settings.value(key, [])
            if isinstance(values, str):
                values = [values]
            return tuple(v for v in values if isinstance(v, str)) if isinstance(values, list) else ()
        legacy_tray = self.settings.value("placement") == "tray"
        monitor = self.settings.value('monitor_id', '')
        if not isinstance(monitor, str) or len(monitor) != 64 or any(c not in '0123456789abcdef' for c in monitor):
            monitor = ''
        focus = self.settings.value('focus_key', '')
        if not isinstance(focus, str) or len(focus) > 200:
            focus = ''
        order = selection('orbit_order')
        def saved(key, default):
            return selection(key) if self.settings.contains(key) else default
        return DisplayOptions(
            choice("size", ("compact", "standard", "prominent"), "standard"),
            choice("theme", ("translucent", "background", "mono"), "translucent"),
            choice("appearance", ("system", "light", "dark"), "system"),
            icons,
            percentages or not icons,
            choice("mode", ("smart", "custom"), "smart"),
            selection("selected"),
            selection("programs"),
            choice("length", ("auto", "wide", "full"), "auto"),
            choice("placement", ("floating", "top", "bottom"), "floating"),
            choice("quota_display", ("used", "remaining"), "used"),
            choice("reset_display", ("off", "inline"), "off"),
            legacy_tray or boolean("tray_mode", "false"),
            boolean("hide_unselected", "false"),
            boolean("cpu_ai", "false"),
            boolean("cpu_programs", "false"),
            choice('monitor_mode', ('last', 'primary', 'selected'), 'last'),
            monitor,
            boolean('return_to_monitor'),
            boolean('provider_names'),
            choice("ring_style", RING_STYLES, "split_plus"),
            choice("ring_color_mode", RING_COLOR_MODES, "severity"),
            _valid_hex(self.settings.value("color_5h"), DEFAULT_ELEMENT_COLORS["5h"]),
            _valid_hex(self.settings.value("color_7d"), DEFAULT_ELEMENT_COLORS["7d"]),
            _valid_hex(self.settings.value("color_model"), DEFAULT_ELEMENT_COLORS["model"]),
            _valid_hex(self.settings.value("color_extra"), DEFAULT_ELEMENT_COLORS["extra"]),
            choice('surface_mode', BAR_MODES, 'classic'),
            choice('resume_surface', ('classic', 'mini', 'capsule', 'orbit'), 'classic'),
            focus,
            order if sorted(order) == sorted(SERVICES) else tuple(SERVICES),
            saved('orbit_services', tuple(SERVICES)),
            saved('taskbar_services', ('auto',)),
            boolean('taskbar_enabled', 'false'),
            boolean('resume_taskbar', 'false'),
            boolean('orbit_hover'),
            choice('orbit_layout', ('auto', 'horizontal', 'vertical', 'fan'), 'auto'),
            saved('orbit_numbers', ('horizontal', 'vertical')),
        )

    def save(self, options):
        for key in (
            "size", "theme", "appearance", "icons", "percentages", "mode", "length",
            "placement", "quota_display", "reset_display", "tray_mode", "hide_unselected",
            "cpu_ai", "cpu_programs", "monitor_mode", "monitor_id", "return_to_monitor",
            "provider_names", "ring_style", "ring_color_mode",
            "color_5h", "color_7d", "color_model", "color_extra",
            'surface_mode', 'resume_surface', 'focus_key',
            'taskbar_enabled', 'resume_taskbar', 'orbit_hover', 'orbit_layout',
        ):
            self.settings.setValue(key, getattr(options, key))
        for key in ('orbit_order', 'orbit_services', 'taskbar_services', 'orbit_numbers'):
            self.settings.setValue(key, list(getattr(options, key)))
        self.settings.setValue("selected", list(options.selected))
        self.settings.setValue("programs", list(options.programs))
        self.sync()

    def position(self):
        point = self.settings.value("position")
        return point if isinstance(point, QPoint) else None

    def save_position(self, point):
        self.settings.setValue("position", point)
        self.sync()

    def sync(self):
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError(tr('표시 설정을 저장할 수 없습니다.'))


def visible_limits(snapshot, provider, options):
    if not snapshot:
        return []
    result = [
        quota
        for quota in snapshot.limits
        if (
            quota.used_percent is not None
            or provider == "antigravity"
            or provider in {"grok", "grokbot"}
            and quota.reset_at_utc is not None
        )
        and (options.mode == "smart" or quota_selected(snapshot, provider, quota.key, options.selected))
    ]
    credits = getattr(snapshot, "codex_credits", None)
    if (
        provider == "codex"
        and credits is not None
        and credits.enabled
        and credits.badge_text is not None
        and (
            options.mode == "smart"
            or quota_selected(snapshot, provider, "codex_credits", options.selected)
        )
    ):
        result.append(
            QuotaLimit(
                "codex_credits",
                tr("크레딧"),
                None,
                badge_text=credits.badge_text,
            )
        )
    return result


def quota_selected(snapshot, provider, key, selected):
    return f"{provider}/{key}" in selected or any(
        f"{provider}/{old}" in selected for old, new in snapshot.aliases.items() if new == key
    )


def empty_provider_text(pane, provider):
    if provider in pane.tasks:
        return tr("조회 중…")
    snapshot = pane.snapshots.get(provider)
    if snapshot:
        return snapshot.notes[0][:24] if snapshot.notes else tr("선택 없음")
    if pane.errors.get(provider) == "USAGE_UNAVAILABLE":
        return tr("사용률 미제공")
    if pane.sessions[provider].tokens is not None and pane.errors.get(provider) != "AUTH_REQUIRED":
        return tr("조회 불가") if pane.errors.get(provider) else tr("조회 대기")
    return tr("로그인")


def program_label(name, metrics):
    """Balance the complete name on at most two lines without eliding it."""
    if metrics.horizontalAdvance(name) <= 80 or len(name) < 2:
        return name
    candidates = []
    for index in range(1, len(name)):
        first, second = name[:index].rstrip(), name[index:].lstrip()
        if not first or not second:
            continue
        width = max(metrics.horizontalAdvance(first), metrics.horizontalAdvance(second))
        natural = (name[index - 1] in " _-:/" or name[index] in " _-:/"
                   or name[index - 1].islower() and name[index].isupper())
        candidates.append((width + (0 if natural else 10), first + "\n" + second))
    return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else name


def keep_on_screen(rect, available):
    """Clamp against a work area in Qt logical pixels, including negative origins."""
    return QPoint(
        max(available.left(), min(rect.x(), available.right() - rect.width() + 1)),
        max(available.top(), min(rect.y(), available.bottom() - rect.height() + 1)),
    )


class NoWheelComboBox(QComboBox):
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


def cpu_text(owner, key):
    value = getattr(owner, "cpu_values", {}).get(key)
    return f"CPU {value.percent:.1f}%" if value and value.percent is not None else "CPU —"


def cpu_tooltip(owner, key):
    value = getattr(owner, "cpu_values", {}).get(key)
    states = {
        "not_running": tr("실행 중인 로컬 AI 프로세스를 찾지 못했습니다."),
        "untracked": tr("프로세스를 특정할 수 없습니다. HTML·문서와 공유 브라우저는 파일별 CPU를 구분할 수 없습니다."),
        "sampling": tr("CPU 측정 중입니다. 다음 갱신을 기다려 주세요."),
        "unavailable": tr("프로세스 종료 또는 접근 제한으로 CPU를 측정할 수 없습니다."),
        "ready": tr("이 PC의 프로세스와 관측된 하위 프로세스 합계 · 전체 CPU 용량 기준 0–100% · 약 2초 간격"),
    }
    return "\n" + cpu_text(owner, key) + " · " + states.get(value.state if value else "sampling", states["unavailable"])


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
        root.addWidget(self.tabs)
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
        self.resume_surface = options.resume_surface
        self.surface_mode = self.combo(form, tr('표시 방식'), [
            (tr('기존 전체 바'), 'classic'), (tr('미니 도킹바 · 이중 링'), 'mini'),
            (tr('트레이 한 칸 · 클릭하여 전체 보기'), 'tray'),
            (tr('집중 캡슐 · 선택한 서비스'), 'capsule'),
            (tr('플로팅 버튼'), 'orbit'),
            (tr('서비스별 작업 표시줄 버튼'), 'taskbar'),
        ], 'tray' if options.tray_mode else options.surface_mode)
        self.taskbar_enabled = QCheckBox(tr('작업 표시줄에도 표시'))
        self.taskbar_enabled.setChecked(options.taskbar_enabled)
        form.addRow(self.taskbar_enabled)
        self.focus_key = options.focus_key
        self.theme = self.combo(form, tr('테마'), [
            (tr('컬러 · 반투명'), "translucent"), (tr('컬러 · 배경'), "background"),
            (tr('단색'), "mono"),
        ], options.theme)
        self.size = self.combo(form, tr('크기'), [
            (tr('작게'), "compact"), (tr('기본'), "standard"), (tr('크게'), "prominent"),
        ], options.size)
        self.appearance = self.combo(form, tr('화면 모드'), [
            (tr('시스템'), "system"), (tr('밝게'), "light"), (tr('어둡게'), "dark"),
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
            visible = mode in ('classic', 'mini', 'capsule', 'orbit')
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
        self.tabs.addTab(program_page, tr('내 프로그램'))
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
            empty = QLabel(tr('등록된 프로그램이 없습니다.\n상세 창의 ‘내 프로그램 → 추가’에서 CMD를 먼저 등록하세요.'))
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

        targets = section(tr('서비스 선택'))
        controls = section(tr('플로팅 버튼 위치와 펼침'))
        extra_scroll = QScrollArea()
        extra_scroll.setWidgetResizable(True)
        extra_scroll.setWidget(page)
        self.tabs.insertTab(1, extra_scroll, tr('플로팅 · 작업 표시줄'))
        self.order = list(options.orbit_order)
        self.slots = []
        self.orbit_checks = {}
        self.task_checks = {}
        for direction, key in zip((tr('위'), tr('오른쪽'), tr('아래'), tr('왼쪽')), self.order, strict=True):
            box = self.combo(controls, direction, [(v, k) for k, v in SERVICES.items()], key)
            self.slots.append(box)
            box.currentIndexChanged.connect(lambda _, b=box: self.swap_slot(b))
        for title, checks, selected in (
            (tr('플로팅 버튼'), self.orbit_checks, options.orbit_services),
            (tr('작업 표시줄'), self.task_checks, options.taskbar_services),
        ):
            row = QHBoxLayout()
            for key, name in SERVICES.items():
                check = QCheckBox(name)
                check.setChecked(key in selected or ('auto' in selected and key in snapshots))
                checks[key] = check
                row.addWidget(check)
            targets.addRow(title, row)
        self.task_auto = QCheckBox(tr('연결된 서비스 자동 선택'))
        self.task_auto.setChecked('auto' in options.taskbar_services)
        for check in self.task_checks.values():
            self.task_auto.toggled.connect(check.setDisabled)
            check.setDisabled(self.task_auto.isChecked())
        targets.addRow(self.task_auto)
        task_hint = QLabel(tr('작업 표시줄 아이콘의 순서는 Windows에서 직접 드래그해 바꿉니다. 위·오른쪽·아래·왼쪽은 플로팅 버튼에만 적용됩니다.'))
        task_hint.setWordWrap(True)
        targets.addRow(task_hint)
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
            mode = self.surface_mode.currentData()
            classic = mode == 'classic'
            for widget in (self.length, self.size, self.reset_display, self.ring_style, self.icons,
                           self.percentages, self.cpu_ai, self.cpu_programs):
                form.setRowVisible(widget, classic)
            for widget in (self.placement, self.monitor_mode, self.monitor_screen, self.return_to_monitor):
                form.setRowVisible(widget, mode in ('classic', 'mini', 'capsule'))
            form.setRowVisible(self.provider_names, mode in ('classic', 'mini', 'capsule'))
            limits.setVisible(mode not in ('orbit', 'taskbar'))
            limit_note.setVisible(mode not in ('orbit', 'taskbar'))
            self.tabs.setTabEnabled(2, classic)
            self.tabs.setTabEnabled(1, mode in ('orbit', 'taskbar') or self.taskbar_enabled.isChecked())
        self.surface_mode.currentIndexChanged.connect(sync_sections)
        self.taskbar_enabled.toggled.connect(sync_sections)
        sync_sections()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(tr('저장'))
        buttons.button(QDialogButtonBox.Save).setObjectName("saveDisplay")
        buttons.button(QDialogButtonBox.Cancel).setText(tr('취소'))
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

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

    def swap_slot(self, box):
        i, j = self.slots.index(box), self.order.index(box.currentData())
        self.order[i], self.order[j] = self.order[j], self.order[i]
        self.slots[j].setCurrentIndex(self.slots[j].findData(self.order[j]))

    def validate(self):
        if self.surface_mode.currentData() == 'orbit' and not any(c.isChecked() for c in self.orbit_checks.values()):
            QMessageBox.warning(self, tr('표시 항목'), tr('플로팅 버튼에 표시할 서비스를 선택하세요.'))
            return
        if ((self.surface_mode.currentData() == 'taskbar' or self.taskbar_enabled.isChecked())
                and not self.task_auto.isChecked() and not any(c.isChecked() for c in self.task_checks.values())):
            QMessageBox.warning(self, tr('표시 항목'), tr('작업 표시줄에 표시할 서비스를 선택하세요.'))
            return
        if not self.icons.isChecked() and not self.percentages.isChecked():
            QMessageBox.warning(self, tr('표시 항목'), tr('링 아이콘 또는 퍼센트 중 하나를 선택하세요.'))
            return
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
        return DisplayOptions(
            size=self.size.currentData(), theme=self.theme.currentData(),
            appearance=self.appearance.currentData(), icons=self.icons.isChecked(),
            percentages=self.percentages.isChecked(), mode=self.mode.currentData(),
            selected=tuple(k for k, c in self.checks.items() if c.isChecked()) + self.unavailable,
            programs=tuple(k for k, c in self.program_checks.items() if c.isChecked())
            + self.unavailable_programs,
            length=self.length.currentData(), placement=self.bar_placement,
            tray_mode=self.surface_mode.currentData() == 'tray',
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
            surface_mode=self.surface_mode.currentData(),
            resume_surface=self.resume_surface,
            focus_key=self.focus_key,
            orbit_order=tuple(self.order),
            orbit_services=tuple(k for k, c in self.orbit_checks.items() if c.isChecked()),
            taskbar_services=(('auto',) if self.task_auto.isChecked() else
                              tuple(k for k, c in self.task_checks.items() if c.isChecked())),
            taskbar_enabled=self.taskbar_enabled.isChecked() and self.surface_mode.currentData() != 'taskbar',
            orbit_layout=self.orbit_layout.currentData(),
            orbit_numbers=tuple(k for k, c in self.number_checks.items() if c.isChecked()),
            orbit_hover=self.hover.isChecked(),
        )


class DisplayEditor(DisplayDialog):
    """The same tested display controls embedded in the single management window."""
    def __init__(self, owner):
        super().__init__(owner, owner.bar.options, owner.usage.snapshots, owner.entries)
        self.owner = owner
        self.setWindowFlags(Qt.Widget)
        self.tabs.setTabText(2, tr("바에 표시할 프로그램"))

    def accept(self):
        if self.owner.bar.apply_options(self.value(), self):
            self.owner.statusBar().showMessage(tr("표시 설정을 저장했습니다."))

    def reject(self):
        self.owner.reset_display_editor()


class UsageBar(QWidget):
    def __init__(self, owner, pane, directory):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.owner = owner
        self.pane = pane
        self.store = DisplayStore(directory)
        self.options = self.store.load()
        self.setWindowTitle(tr('UsageDesk · 사용량 바'))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.items = []
        self.drag_offset = None
        self._positioned = False
        self._signature = None
        self._moving_monitor = False
        self._drag_screen = None
        self._active_monitor_id = None
        self._transition_start: float | None = None
        self._transition_from_remaining: bool = self.options.quota_display == "remaining"
        self._transition_to_remaining: bool = self.options.quota_display == "remaining"
        self._transition_timer = QTimer(self)
        self._transition_timer.setInterval(16)
        self._transition_timer.timeout.connect(self._tick_transition)
        self._spinner_angle = 0.0
        self._spinner_timer = QTimer(self)
        self._spinner_timer.setInterval(60)
        self._spinner_timer.timeout.connect(self._tick_spinner)
        self.dock = TopDock(self)
        QApplication.instance().aboutToQuit.connect(self.dock.remove)
        self.service_images = {
            key: service_icon(key)
            for key in PROVIDER_NAMES
        }
        self.compact = CompactSurfaces(self, visible_limits)
        self.pane.changed.connect(self.refresh)
        app = QApplication.instance()
        app.screenAdded.connect(self.screen_added)
        app.screenRemoved.connect(self.monitors_changed)
        app.primaryScreenChanged.connect(self.monitors_changed)
        app.paletteChanged.connect(self.refresh)
        for screen in app.screens():
            self.screen_added(screen)
        self.refresh()

    def screen_added(self, screen):
        screen.availableGeometryChanged.connect(self.relayout)
        screen.geometryChanged.connect(self.monitors_changed)
        self.monitors_changed()

    def screens(self):
        return QApplication.screens()

    def primary_screen(self):
        return QApplication.primaryScreen()

    def target_screen(self):
        screens = self.screens()
        if self._drag_screen in screens:
            return self._drag_screen
        return choose_screen(screens, self.primary_screen(), self.options.monitor_mode,
                             self.options.monitor_id, self.store.position(),
                             self.screen() if self._positioned else None)

    def monitors_changed(self, *_):
        self._active_monitor_id = None
        QTimer.singleShot(0, self.sync_monitor)

    def sync_monitor(self):
        if self.compact.orbit:
            self.compact.orbit.restore()
        if self._moving_monitor or not self._positioned or getattr(self.owner, 'quitting', False):
            return
        screen = self.target_screen()
        if screen is None:
            return
        identifier = screen_id(screen)
        if (self.options.monitor_mode != 'primary' and self.options.monitor_id
                and not self.options.return_to_monitor
                and not any(screen_id(s) == self.options.monitor_id for s in self.screens())):
            options = replace(self.options, monitor_id=identifier)
            try:
                self.store.save(options)
            except OSError:
                self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.options = options
        if self._active_monitor_id != identifier:
            self.dock.remove()
            self.place_on_screen(screen)
            self._signature = None
        self.relayout()

    def place_on_screen(self, screen, position=None):
        self._moving_monitor = True
        try:
            self._active_monitor_id = screen_id(screen)
            # Set Qt's target first; its old DPI can lag while crossing displays.
            if QApplication.platformName() == 'windows':
                self.winId()
                self.windowHandle().setScreen(screen)
            area = screen.geometry() if self.options.placement in ('top', 'bottom') else screen.availableGeometry()
            if self.options.placement in ('top', 'bottom'):
                self.setFixedWidth(area.width())
                self.move(area.left(), area.bottom() - self.height() + 1
                          if self.options.placement == 'bottom' else area.top())
            else:
                position = position if position is not None else self.pos()
                self.move(keep_on_screen(QRect(position, self.size()), area))
        finally:
            self._moving_monitor = False

    def populate_monitor_menu(self, menu):
        menu.clear()
        target = self.target_screen()
        for screen in self.screens():
            identifier = screen_id(screen)
            action = menu.addAction(screen_label(screen, self.primary_screen()).replace('&', '&&'))
            action.setCheckable(True)
            action.setChecked(screen is target)
            action.setData(identifier)
            action.triggered.connect(lambda checked=False, key=identifier: self.move_to_monitor(key))
        if not self.screens():
            menu.addAction(tr('사용 가능한 모니터가 없습니다.')).setEnabled(False)

    def move_to_monitor(self, identifier):
        screen = next((s for s in self.screens() if screen_id(s) == identifier), None)
        if screen is None:
            QMessageBox.warning(self, tr('모니터 이동'), tr('선택한 모니터가 분리되었습니다. 목록을 다시 열어 주세요.'))
            return False
        options = replace(self.options, monitor_mode='selected', monitor_id=identifier)
        if not self.apply_options(options):
            return False
        self.persist_position()
        editor = getattr(self.owner, 'display_editor', None)
        if editor is not None:
            editor.set_monitor_options(self.options)
        return True

    def relayout(self, *_):
        if self.compact.orbit:
            self.compact.orbit.restore()
        if self._moving_monitor:
            return
        if self.dock.busy:  # Never drop a display change: run it after the dock pass.
            QTimer.singleShot(0, self.relayout)
            return
        self._signature = None
        self.refresh()

    def colors(self):
        dark = self.options.appearance == "dark" or (
            self.options.appearance == "system"
            and QApplication.palette().window().color().lightness() < 128
        )
        foreground = QColor("#f3f5f8" if dark else "#202633")
        background = QColor("#20242c" if dark else "#fafbfe")
        if self.options.theme == "translucent":
            background.setAlpha(232)
        return foreground, background, QColor("#444c5b" if dark else "#dce1e9")

    def refresh(self, *_):
        self.compact.refresh()
        if self.options.surface_mode != 'classic':
            return
        # Keep pointer targets stable on the one-second controller tick.
        stale = tuple(
            (key, bool(self.pane.errors.get(key)) or
             (datetime.now(UTC) - snapshot.fetched_at).total_seconds() > 360)
            for key, snapshot in self.pane.snapshots.items()
        )
        signature = (self.options, repr(self.pane.snapshots), tuple(self.pane.errors.items()),
                     int(datetime.now(UTC).timestamp()) // 60
                     if self.options.reset_display != "off" else None,
                     tuple(self.pane.tasks), stale,
                     tuple(card[0].text() for card in self.pane.cards.values()),
                     tuple(getattr(self.owner, "entries", ())))
        if self.pane.is_visually_refreshing():
            if not self._spinner_timer.isActive():
                self._spinner_timer.start()
        elif self._spinner_timer.isActive():
            self._spinner_timer.stop()
            self._spinner_angle = 0.0
        if signature != self._signature:
            self._signature = signature
            self.rebuild(dict(stale))
        self.update()

    def _tick_transition(self):
        if self._transition_start is None:
            self._transition_timer.stop()
            return
        if time.monotonic() - self._transition_start >= SPRING_DURATION:
            self._transition_start = None
            self._transition_timer.stop()
        self.update()

    def _tick_spinner(self):
        if not self.pane.is_visually_refreshing():
            self._spinner_timer.stop()
            self._spinner_angle = 0.0
            self.update()
            return
        self._spinner_angle = (self._spinner_angle + 28.0) % 360.0
        self.update()

    def toggle_quota_display(self):
        """One-click used <-> remaining toggle with spring arc animation."""
        was_remaining = self.options.quota_display == "remaining"
        next_mode = "used" if was_remaining else "remaining"
        options = replace(self.options, quota_display=next_mode)
        try:
            self.store.save(options)
        except OSError:
            self.setToolTip(tr("표시 설정을 저장할 수 없습니다."))
            return False
        self.options = options
        self._transition_from_remaining = was_remaining
        self._transition_to_remaining = not was_remaining
        self._transition_start = time.monotonic()
        self._transition_timer.start()
        self._signature = None
        self.refresh()
        self.pane.render()
        if hasattr(self.owner, "reset_display_editor"):
            self.owner.reset_display_editor()
        if hasattr(self.owner, "render"):
            self.owner.render()
        return True

    def rebuild(self, stale):
        height, font_size = {"compact": (34, 9), "standard": (42, 10), "prominent": (50, 12)}[
            self.options.size
        ]
        self.setFont(QFont("Segoe UI", font_size))
        metrics = QFontMetrics(self.font())
        caption_font = QFont(self.font())
        caption_font.setPointSizeF(max(7, font_size - 2))
        caption_metrics = QFontMetrics(caption_font if self.options.percentages else self.font())
        available = self.available_geometry()
        maximum = max(200, available.width() - (0 if self.options.placement in ("top", "bottom") else 24))
        self.program_entries = [e for e in getattr(self.owner, "entries", ())
                                if e.id in self.options.programs]
        providers = [(key, name) for key, name in PROVIDER_NAMES.items()
                     if key in self.pane.cards and
                     (key not in {'grokbot', 'antigravity'} or key in self.pane.snapshots
                      or self.pane.sessions[key].tokens is not None)]
        if self.options.hide_unselected and self.options.mode == "custom":
            providers = [(key, name) for key, name in providers
                         if any(s.startswith(key + "/") for s in self.options.selected)]
        budgets, demands, title_widths = {}, {}, {}
        for provider, name in providers:
            snapshot = self.pane.snapshots.get(provider)
            if self.options.provider_names:
                title_width = max(metrics.horizontalAdvance(name),
                                  caption_metrics.horizontalAdvance("CPU 100.0%") if self.options.cpu_ai else 0) + 42
            elif self.options.cpu_ai:
                title_width = max(35, QFontMetrics(caption_font).horizontalAdvance('CPU 100.0%') + 12)
            else:
                title_width = 35
            title_widths[provider] = title_width
            quotas = visible_limits(snapshot, provider, self.options)
            if quotas:
                content = sum(max(metrics.horizontalAdvance(
                    percentage_text(q, self.options, provider, snapshot)),
                    caption_metrics.horizontalAdvance(quota_caption(q, self.options, provider=provider, snapshot=snapshot)))
                    + (25 if self.options.icons else 0) + 16 for q in quotas)
            else:
                text = empty_provider_text(self.pane, provider)
                content = metrics.horizontalAdvance(text) + 18
            demands[provider] = title_width + max(44, content)
            budgets[provider] = title_width + 44
        # Two-line full names, then tighter spacing, one font step, and spare bar space.
        normal_budget = min(360, maximum // 3)
        self.cpu_program_width = caption_metrics.horizontalAdvance("CPU 100.0%") + 12 if self.options.cpu_programs else 0
        self.program_padding = 6
        self.program_font = QFont(self.font())
        self.program_font.setPointSize(max(8, font_size - 1))

        def program_rows():
            program_metrics = QFontMetrics(self.program_font)
            rows = []
            for entry in self.program_entries:
                text = program_label(entry.name, program_metrics)
                width = max(program_metrics.horizontalAdvance(line) for line in text.split("\n"))
                rows.append((width + self.program_padding * 2 + self.cpu_program_width, "program", text, entry.id,
                             tr('{p0}\n{p1}\n클릭하여 열기', p0=entry.name, p1=entry.script_path)
                             + (cpu_tooltip(self.owner, entry.id) if self.options.cpu_programs else "")))
            return rows

        rows = program_rows()
        if sum(row[0] for row in rows) > normal_budget:
            self.program_padding = 4
            rows = program_rows()
        if sum(row[0] for row in rows) > normal_budget:
            self.program_font.setPointSize(max(8, font_size - 2))
            rows = program_rows()
        # Height must accommodate both lines at the current DPI, without shrinking gauges.
        if rows:
            height = max(height, QFontMetrics(self.program_font).lineSpacing() * 2 + 4)
        available_content = max(0, maximum - 28 - 96 - 8 * len(providers))
        spare = max(0, available_content - sum(demands.values()) - 12)
        program_budget = min(max(normal_budget, spare),
                             max(44, available_content - sum(budgets.values()) - 12))
        program_items, self.hidden_programs = [], []
        program_width = 0
        for index, row in enumerate(rows):
            reserve = 44 if index < len(rows) - 1 else 0
            if program_width + row[0] + reserve > program_budget:
                self.hidden_programs = self.program_entries[index:]
                program_items.append((44, "programs", f"+{len(self.hidden_programs)}", "",
                                      tr('바에 선택한 나머지 프로그램 · 전체 이름으로 표시')))
                program_width += 44
                break
            program_items.append(row)
            program_width += row[0]
        if program_items:
            program_width += 12
        total_budget = max(0, available_content - program_width)
        if sum(budgets.values()) > total_budget:
            budgets = dict.fromkeys(budgets, total_budget // len(providers))
        else:
            remaining_budget = total_budget - sum(budgets.values())
            while remaining_budget:
                needy = [key for key in budgets if budgets[key] < demands[key]]
                if not needy:
                    break
                share = max(1, remaining_budget // len(needy))
                for key in needy:
                    added = min(share, demands[key] - budgets[key], remaining_budget)
                    budgets[key] += added
                    remaining_budget -= added
        items = []
        x = 28
        for provider, name in providers:
            budget = budgets[provider]
            snapshot = self.pane.snapshots.get(provider)
            title = name if self.options.provider_names else ''
            width = min(title_widths[provider], max(35, budget - 44))
            status = name + '\n' + self.pane.cards[provider][0].text()
            if self.options.cpu_ai:
                status += cpu_tooltip(self.owner, provider)
            items.append((QRect(x, 0, width, height), "provider", title, None, provider, status))
            x += width
            remaining = budget - width
            quotas = visible_limits(snapshot, provider, self.options)
            if not quotas:
                text = empty_provider_text(self.pane, provider)
                width = min(max(40, remaining), metrics.horizontalAdvance(text) + 18)
                items.append((QRect(x, 0, width, height), "detail", text, None, provider, status))
                x += width
            for index, quota in enumerate(quotas):
                text = percentage_text(quota, self.options, provider, snapshot)
                caption = quota_caption(quota, self.options, provider=provider, snapshot=snapshot)
                width = max(metrics.horizontalAdvance(text), caption_metrics.horizontalAdvance(caption))
                width += (25 if self.options.icons else 0) + 16
                reserve = 44 if index < len(quotas) - 1 else 0
                if width + reserve > remaining:
                    count = len(quotas) - index
                    items.append((QRect(x, 0, 44, height), "detail", f"+{count}", None,
                                  provider, tr('상세 창에서 전체 한도 보기')))
                    x += 44
                    break
                tooltip = (tr('{p0} · {p1}\n사용률 미제공 · 인증 연결됨', p0=name, p1=quota.label)
                           if quota.used_percent is None else
                           tr('{p0} · {p1}\n사용 {p2:g}%', p0=name, p1=quota.label, p2=quota.used_percent))
                if quota.reset_at_utc:
                    tooltip += tr('\n초기화 {p0:%m-%d %H:%M}', p0=quota.reset_at_utc.astimezone())
                tooltip += weekly_explanation(quota, provider, snapshot)
                tooltip += f"\n{status}"
                items.append((QRect(x, 0, width, height), "detail", text, quota, provider, tooltip))
                x += width
                remaining -= width
            x += 8
        content_width = x + program_width + 96
        target_width = content_width
        if self.options.length == "wide":
            target_width = max(content_width, min(800, maximum))
        if self.options.length == "full" or self.options.placement in ("top", "bottom"):
            target_width = maximum
        x = max(x, target_width - program_width - 96)
        self.program_separator = x if program_items else None
        if program_items:
            x += 12
        for width, action, text, entry_id, tooltip in program_items:
            items.append((QRect(x, 0, width, height), action, text, None, entry_id, tooltip))
            x += width
        for action, text, tooltip in (
            ("refresh", "↻", tr('사용량 새로고침')),
            ("settings", "⚙", tr('표시 설정')),
            ("menu", "⋯", tr('프로그램 · 위치 초기화 · 종료')),
        ):
            items.append((QRect(x, 0, 30, height), action, text, None, "", tooltip))
            x += 30
        self.items = items
        self.setFixedSize(x + 6, height)
        self.setAccessibleName(tr('UsageDesk 사용량 바. ') + "; ".join(item[5] for item in items))
        self.reposition()

    def available_geometry(self):
        screen = self.target_screen()
        if self.options.placement in ("top", "bottom"):
            return screen.geometry()
        return screen.availableGeometry()

    def reposition(self, *_):
        if self.options.tray_mode:
            return
        if self._positioned and not self._moving_monitor:
            target = self.target_screen()
            if target is not None and self._active_monitor_id != screen_id(target):
                self.dock.remove()
                self.place_on_screen(target)
        if self.options.placement in ("top", "bottom"):
            self.dock.schedule()
            return
        if self._positioned:
            self.move(keep_on_screen(self.geometry(), self.available_geometry()))

    def tray_only(self):
        if not getattr(self.owner, "tray_available", True):
            QMessageBox.warning(self, tr('트레이 사용 불가'), tr('시스템 트레이를 사용할 수 없어 바를 유지합니다.'))
            return
        options = replace(self.options, tray_mode=True, surface_mode='tray',
                          taskbar_enabled=False, resume_taskbar=self.options.taskbar_enabled,
                          resume_surface=self.options.surface_mode
                          if self.options.surface_mode in ('classic', 'mini', 'capsule', 'orbit')
                          else self.options.resume_surface)
        try:
            if self.isVisible():
                self.store.save_position(self.pos())
            self.store.save(options)
        except OSError:
            QMessageBox.warning(self, tr('저장 실패'), tr('트레이 모드를 저장할 수 없습니다.'))
            return
        self.options = options
        self.compact.show()
        self.dock.remove()
        self.hide()
        self.owner.hide()

    def restore_bar(self):
        if self.options.tray_mode or self.options.surface_mode in ('tray', 'taskbar'):
            options = replace(self.options, tray_mode=False, surface_mode=self.options.resume_surface,
                              taskbar_enabled=self.options.taskbar_enabled or self.options.resume_taskbar,
                              resume_taskbar=False)
            try:
                self.store.save(options)
            except OSError:
                QMessageBox.warning(self, tr('저장 실패'), tr('바 표시 설정을 저장할 수 없습니다.'))
                return
            self.options = options
            self.refresh()
        self.show_bar()

    def show_bar(self):
        if self.options.surface_mode != 'classic':
            self.compact.show()
            return
        if self.options.tray_mode and getattr(self.owner, "tray_available", True):
            self.dock.remove()
            self.hide()
            return
        if not self._positioned:
            position = self.store.position()
            screen = self.target_screen()
            area = screen.availableGeometry()
            if position is None:
                position = QPoint(area.right() - self.width() - 12, area.top() + 10)
            self._positioned = True
            self.place_on_screen(screen, position)
            if self.options.monitor_mode == 'last' and not self.options.monitor_id:
                options = replace(self.options, monitor_id=screen_id(screen))
                try:
                    self.store.save(options)
                    self.options = options
                except OSError:
                    self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.relayout()
            self.sync_monitor()
        self.reposition()
        self.show()
        self.raise_()
        if self.options.placement in ("top", "bottom"):
            self.dock.update()

    def reset_position(self):
        primary = self.primary_screen()
        options = replace(self.options, monitor_mode='last', monitor_id=screen_id(primary))
        if not self.apply_options(options):
            return
        area = primary.availableGeometry()
        self.move(area.right() - self.width() - 12, area.top() + 10)
        self.reposition()
        self.persist_position()
        self.show_bar()

    def persist_position(self):
        try:
            self.store.save_position(self.pos())
        except OSError:
            self.setToolTip(tr('위치 저장 실패 · 이번 실행에서만 적용됩니다.'))

    def settings_dialog(self):
        if hasattr(self.owner, "open_settings"):
            self.owner.open_settings(4)
            return
        dialog = DisplayDialog(self, self.options, self.pane.snapshots,
                               getattr(self.owner, "entries", ()))
        if dialog.exec() == QDialog.Accepted:
            self.apply_options(dialog.value(), dialog)
        dialog.deleteLater()

    def apply_options(self, options, dialog=None):
        if options.tray_mode and not getattr(self.owner, "tray_available", True):
            QMessageBox.warning(dialog, tr('트레이 사용 불가'), tr('시스템 트레이를 사용할 수 없어 기존 배치를 유지합니다.'))
            return False
        if (options.monitor_mode != 'primary' and options.monitor_id
                and not options.return_to_monitor
                and not any(screen_id(s) == options.monitor_id for s in self.screens())):
            options = replace(options, monitor_id=screen_id(self.primary_screen()))
        try:
            if options.tray_mode and self.isVisible():
                self.store.save_position(self.pos())
            self.store.save(options)
        except OSError:
            QMessageBox.warning(dialog, tr('저장 실패'), tr('표시 설정을 저장할 수 없습니다.'))
            return False
        self.dock.remove()
        self.options = options
        self._active_monitor_id = None
        if options.surface_mode != 'classic':
            self.hide()
            self.compact.show()
            return True
        target = self.target_screen()
        if target is not None and not options.tray_mode:
            self.place_on_screen(target)
        self.refresh()
        if self.options.tray_mode:
            self.tray_only()
            return True
        self.show_bar()
        if self.options.placement in ("top", "bottom"):
            self.dock.update()
        else:
            position = self.store.position()
            if position is not None:
                self.move(position)
            self.reposition()
        return True

    def display_visible(self):
        if self.compact.orbit and self.compact.orbit.isVisible():
            return True
        ribbon = self.compact.ribbon
        return self.isVisible() or bool(ribbon and ribbon.isVisible()) or bool(self.compact.windows)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        foreground, background, border = self.colors()
        painter.setPen(QPen(border, 1))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 11, 11)
        painter.setPen(border)
        for column in (11, 16):
            for row in (-5, 0, 5):
                painter.drawPoint(column, self.height() // 2 + row)
        if self.program_separator is not None:
            painter.drawLine(self.program_separator + 5, 10, self.program_separator + 5,
                             self.height() - 10)
        for rect, action, text, quota, provider, _tooltip in self.items:
            painter.setPen(foreground)
            if action == "provider":
                pixmap = self.service_images[provider]
                if not self.options.provider_names:
                    size = min(23, rect.height() - 16) if self.options.cpu_ai else 23
                    top = 2 if self.options.cpu_ai else (rect.height() - size) // 2
                    painter.drawPixmap(QRect(rect.left() + (rect.width() - size) // 2,
                                             top, size, size), pixmap)
                    if self.options.cpu_ai:
                        painter.save()
                        font = QFont(self.font())
                        font.setPointSizeF(max(7, font.pointSizeF() - 2))
                        painter.setFont(font)
                        painter.drawText(rect.adjusted(2, size + 2, -2, -1),
                                         Qt.AlignHCenter | Qt.AlignBottom, cpu_text(self.owner, provider))
                        painter.restore()
                    continue
                painter.drawPixmap(QRect(rect.left() + 5, (rect.height() - 23) // 2, 23, 23), pixmap)
                caption = painter.fontMetrics().elidedText(text, Qt.ElideRight, rect.width() - 28)
                painter.drawText(rect.adjusted(28, 0, 0, -12 if self.options.cpu_ai else 0), Qt.AlignCenter, caption)
                if self.options.cpu_ai:
                    painter.save()
                    font = QFont(self.font())
                    font.setPointSizeF(max(7, font.pointSizeF() - 2))
                    painter.setFont(font)
                    painter.drawText(rect.adjusted(28, 17, 0, 0), Qt.AlignCenter, cpu_text(self.owner, provider))
                    painter.restore()
                continue
            if action in ("program", "programs"):
                painter.save()
                painter.setFont(self.program_font)
                padding = self.program_padding if action == "program" else 4
                cpu_width = self.cpu_program_width if action == "program" else 0
                painter.drawText(rect.adjusted(padding, 0, -padding-cpu_width, 0), Qt.AlignCenter, text)
                if cpu_width:
                    font = QFont(self.font())
                    font.setPointSizeF(max(7, font.pointSizeF() - 2))
                    painter.setFont(font)
                    painter.drawText(QRect(rect.right()-cpu_width, 0, cpu_width, rect.height()),
                                     Qt.AlignCenter, cpu_text(self.owner, provider))
                painter.restore()
                continue
            if action != "detail":
                # Draw controls as vectors: no missing glyphs on Windows/offscreen fonts.
                center = rect.center()
                x, y = center.x(), center.y()
                painter.setPen(QPen(foreground, 1.5, Qt.SolidLine, Qt.RoundCap))
                painter.setBrush(Qt.NoBrush)
                if action == "refresh":
                    painter.save()
                    painter.translate(x, y)
                    if self.pane.is_visually_refreshing():
                        painter.rotate(self._spinner_angle)
                    painter.drawArc(QRectF(-6, -6, 12, 12), 45 * 16, 290 * 16)
                    painter.drawLine(5, -6, 5, -1)
                    painter.drawLine(5, -1, 0, -1)
                    painter.restore()
                elif action == "settings":
                    for offset, knob in ((-5, -2), (0, 3), (5, -3)):
                        painter.drawLine(x - 7, y + offset, x + 7, y + offset)
                        painter.setBrush(background)
                        painter.drawEllipse(QRectF(x + knob - 2, y + offset - 2, 4, 4))
                else:
                    painter.setBrush(foreground)
                    for offset in (-5, 0, 5):
                        painter.drawEllipse(QRectF(x + offset - 1, y - 1, 2, 2))
                    if getattr(self.owner, "has_unacknowledged_update", lambda: False)():
                        painter.setPen(Qt.NoPen)
                        painter.setBrush(QColor("#ef4444"))
                        painter.drawEllipse(QRectF(x + 6, y - 9, 6, 6))
                continue
            if quota is None:
                painter.drawText(rect, Qt.AlignCenter, text)
                continue
            snapshot = self.pane.snapshots.get(provider)
            model_index = sum(
                1
                for prev in (snapshot.limits if snapshot else ())
                if prev is not quota
                and prev.key.startswith(("weekly_scoped:", "seven_day_"))
                and prev.key != "seven_day"
                and (snapshot.limits.index(prev) < snapshot.limits.index(quota) if quota in snapshot.limits else False)
            )
            shape = resolve_gauge_shape(
                quota, provider, model_index, ring_style=self.options.ring_style
            )
            color_mode = "mono" if self.options.theme == "mono" else self.options.ring_color_mode
            color = QColor(
                resolve_limit_color_hex(
                    quota,
                    provider,
                    snapshot,
                    model_index=model_index,
                    color_mode=color_mode,
                    custom_colors={
                        "5h": self.options.color_5h,
                        "7d": self.options.color_7d,
                        "model": self.options.color_model,
                        "extra": self.options.color_extra,
                    },
                    mono_hex=foreground.name(),
                )
            )
            left = rect.left() + 5
            if self.options.icons:
                gauge_rect = QRectF(left, (rect.height() - 19) / 2, 19, 19)
                if quota.badge_text is not None:
                    paint_quota_gauge(
                        painter,
                        gauge_rect,
                        shape,
                        border,
                        color,
                        None,
                        None,
                        badge_text=quota.badge_text,
                        text_color=foreground,
                    )
                else:
                    exhausted = exhausted_weekly(quota, provider, snapshot) is not None
                    used_val = 100.0 if exhausted else quota.used_percent
                    start_f = end_f = None
                    if used_val is not None:
                        if self._transition_start is not None:
                            elapsed = time.monotonic() - self._transition_start
                            prog = spring_progress(elapsed)
                            s_range = fill_range(used_val, self._transition_from_remaining)
                            e_range = fill_range(used_val, self._transition_to_remaining)
                            cur = interpolate_fill(s_range, e_range, prog)
                            start_f, end_f = cur.start, cur.end
                        else:
                            cur = fill_range(used_val, self.options.quota_display == "remaining")
                            start_f, end_f = cur.start, cur.end
                    paint_quota_gauge(painter, gauge_rect, shape, border, color, start_f, end_f)
                left += 25
            painter.setPen(foreground)
            text_rect = QRect(left, rect.top(), rect.right() - left, rect.height())
            if self.options.percentages:
                shown_text = text
                if self._transition_start is not None and quota.badge_text is None:
                    exhausted = exhausted_weekly(quota, provider, snapshot) is not None
                    used_val = 100.0 if exhausted else quota.used_percent
                    if used_val is not None:
                        t_clamped = min(
                            1.0, max(0.0, (time.monotonic() - self._transition_start) / SPRING_DURATION)
                        )
                        from_v = (100.0 - min(100.0, used_val)) if self._transition_from_remaining else min(100.0, used_val)
                        to_v = (100.0 - min(100.0, used_val)) if self._transition_to_remaining else min(100.0, used_val)
                        interp_v = round(from_v + (to_v - from_v) * t_clamped)
                        shown_text = f"{interp_v}%"
                painter.drawText(text_rect.adjusted(0, 0, 0, -12), Qt.AlignVCenter | Qt.AlignLeft, shown_text)
                font = painter.font()
                small = QFont(font)
                small.setPointSizeF(max(7, font.pointSizeF() - 2))
                painter.setFont(small)
                painter.setPen(color)
                painter.drawText(text_rect.adjusted(0, 17, 0, 0), Qt.AlignVCenter | Qt.AlignLeft,
                                 quota_caption(quota, self.options, provider=provider, snapshot=snapshot))
                painter.setFont(font)
            else:
                painter.drawText(text_rect, Qt.AlignCenter, quota_caption(quota, self.options, provider=provider, snapshot=snapshot))

    def tooltip_at(self, position, now=None):
        time_format = getattr(getattr(self.pane, "prefs", None), "time_format", "system")
        for rect, _action, _text, quota, provider, tooltip in self.items:
            if not rect.contains(position):
                continue
            if quota is None:
                return tooltip, rect
            now = now or datetime.now(UTC)
            name = PROVIDER_NAMES.get(provider, provider.title())
            if quota.badge_text is not None:
                text = tr("{p0} · {p1}\n잔액 {p2}", p0=name, p1=quota.label, p2=quota.badge_text)
            else:
                text = (
                    tr("{p0} · {p1}\n사용률 미제공 · 인증 연결됨", p0=name, p1=quota.label)
                    if quota.used_percent is None
                    else tr(
                        "{p0} · {p1}\n사용 {p2:g}% · 남음 {p3:g}%",
                        p0=name,
                        p1=quota.label,
                        p2=quota.used_percent,
                        p3=quota.remaining_percent,
                    )
                )
            if quota.detail:
                text += f"\n{quota.detail}"
            if quota.reset_at_utc:
                seconds = max(0, int((quota.reset_at_utc - now).total_seconds()))
                remaining = (
                    tr(
                        "{p0}일 {p1}시간 {p2}분 남음",
                        p0=seconds // 86400,
                        p1=seconds % 86400 // 3600,
                        p2=seconds % 3600 // 60,
                    )
                    if seconds >= 60
                    else tr("{p0}초 남음", p0=seconds)
                    if seconds
                    else tr("초기화 확인 대기")
                )
                formatted = format_clock_time(quota.reset_at_utc, time_format, include_date=True)
                tz = quota.reset_at_utc.astimezone().tzname() or ""
                text += tr(
                    "\n초기화 {p0}\n{p1}",
                    p0=f"{quota.reset_at_utc.astimezone():%Y-}{formatted}" + (f" {tz}" if tz else ""),
                    p1=remaining,
                )
            elif quota.badge_text is None:
                text += tr("\n초기화 시간 미제공")
            text += weekly_explanation(
                quota, provider, self.pane.snapshots.get(provider), time_format=time_format
            )
            text += "\n" + self.pane.cards[provider][0].text()
            return text, rect
        return (
            tr("고정된 바 · 표시 설정에서 배치 변경")
            if self.options.placement in ("top", "bottom")
            else tr("드래그하여 이동 · 오른쪽 클릭으로 메뉴 열기")
        ), QRect(0, 0, 28, self.height())

    def _popup_context_menu(self, local_pos, global_pos):
        target_provider = None
        for rect, action, _text, _quota, provider, _tooltip in self.items:
            if rect.contains(local_pos) and action in ("provider", "detail") and provider:
                target_provider = provider
                break
        if target_provider is None:
            self.owner.tray_menu.popup(global_pos)
            return
        previous = getattr(self, "_provider_context_menu", None)
        if previous is not None:
            previous.deleteLater()
        menu = QMenu(self)
        pname = PROVIDER_NAMES.get(target_provider, target_provider.title())
        menu.addAction(
            tr("{p0}만 새로고침", p0=pname),
            lambda k=target_provider: self.pane.refresh(k, True),
        )
        menu.addAction(tr("사용량 / 잔량 전환"), self.toggle_quota_display)
        session = self.pane.sessions.get(target_provider)
        if session is not None and hasattr(session, "list_accounts"):
            accounts = session.list_accounts()
            if len(accounts) > 1:
                acc_menu = menu.addMenu(tr("{p0} 계정 전환", p0=pname))
                active = session.active_account()
                for rec in accounts:
                    act = acc_menu.addAction(rec.display_name.replace("&", "&&"))
                    act.setCheckable(True)
                    act.setChecked(active is not None and rec.id == active.id)
                    act.triggered.connect(
                        lambda checked=False, k=target_provider, aid=rec.id: self.pane.switch_account(k, aid)
                    )
        status_url = STATUS_PAGE_URLS.get(target_provider)
        if status_url:
            menu.addAction(
                tr("{p0} 상태 페이지", p0=pname),
                lambda u=status_url: QDesktopServices.openUrl(QUrl(u)),
            )
        menu.addSeparator()
        for act in self.owner.tray_menu.actions():
            menu.addAction(act)
        self._provider_context_menu = menu
        menu.popup(global_pos)

    def event(self, event):
        if event.type() == QEvent.ToolTip and hasattr(self, "items"):
            if self.drag_offset is None:
                text, rect = self.tooltip_at(event.pos())
                QToolTip.showText(event.globalPos(), text, self, rect, 20000)
                event.accept()
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        if event.type() in (QEvent.Leave, QEvent.Hide, QEvent.MouseButtonPress):
            QToolTip.hideText()
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._popup_context_menu(event.position().toPoint(), event.globalPosition().toPoint())
        elif event.button() == Qt.MiddleButton:
            for rect, action, _text, quota, _provider, _tooltip in self.items:
                if rect.contains(event.position().toPoint()) and action == "detail" and quota is not None:
                    self.toggle_quota_display()
                    return
        elif (event.button() == Qt.LeftButton and event.position().x() < 28
              and self.options.placement == "floating"):
            self.drag_offset = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None:
            position = event.globalPosition().toPoint() - self.drag_offset
            screen = QApplication.screenAt(event.globalPosition().toPoint())
            if screen:
                self._drag_screen = screen
                position = keep_on_screen(QRect(position, self.size()), screen.availableGeometry())
            self.move(position)
            return
        self.setCursor(Qt.OpenHandCursor if event.position().x() < 28
                       and self.options.placement == "floating" else Qt.PointingHandCursor)
        for rect, _action, _text, _quota, _provider, tooltip in self.items:
            if rect.contains(event.position().toPoint()):
                self.setToolTip(tooltip)
                return
        self.setToolTip(tr('고정된 바 · 표시 설정에서 배치 변경') if self.options.placement in ("top", "bottom")
                        else tr('드래그하여 이동 · 오른쪽 클릭으로 메뉴 열기'))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self.drag_offset is not None:
            screen = self._drag_screen or screen_at(self.frameGeometry().center(), self.screens())
            if screen is not None:
                options = replace(self.options, monitor_mode='last', monitor_id=screen_id(screen))
                try:
                    self.store.save(options)
                    self.options = options
                    self._active_monitor_id = screen_id(screen)
                except OSError:
                    self.setToolTip(tr('모니터 위치 저장 실패 · 이번 실행에서만 적용됩니다.'))
            self.drag_offset = None
            self._drag_screen = None
            self._positioned = True
            self.relayout()
            self.persist_position()
            self.setCursor(Qt.OpenHandCursor)
            return
        for rect, action, _text, _quota, provider, _tooltip in self.items:
            if rect.contains(event.position().toPoint()):
                if action in ("detail", "provider"):
                    self.owner.open_tab(0)
                elif action == "program":
                    entry = next((e for e in getattr(self.owner, "entries", ())
                                  if e.id == provider), None)
                    if entry is not None:
                        self.owner.launch(entry)
                elif action == "programs":
                    previous_menu = getattr(self, "program_menu", None)
                    if previous_menu is not None:
                        previous_menu.deleteLater()
                    self.program_menu = QMenu(self)
                    for entry in self.hidden_programs:
                        self.program_menu.addAction(entry.name.replace("&", "&&"),
                                                    lambda e=entry: self.owner.launch(e))
                    self.program_menu.popup(event.globalPosition().toPoint())
                elif action == "refresh":
                    self.pane.refresh_all()
                elif action == "settings":
                    self.settings_dialog()
                elif action == "menu":
                    self.owner.tray_menu.popup(event.globalPosition().toPoint())
                break

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.owner.open_tab(0)
        elif event.key() == Qt.Key_Menu:
            self.owner.tray_menu.popup(self.mapToGlobal(QPoint(0, self.height())))
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if not self.owner.quitting:
            event.ignore()
            self.owner.open_tab(0)
        else:
            self.dock.remove()
            event.accept()

    def nativeEvent(self, event_type, message):
        if hasattr(self, "dock"):
            self.dock.native_event(message)
        try:
            import ctypes
            import sys
            from ctypes import wintypes

            if sys.platform == "win32":
                msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
                if msg.message == WM_POWERBROADCAST and msg.wParam in (
                    PBT_APMRESUMEAUTOMATIC,
                    PBT_APMRESUMESUSPEND,
                ):
                    QTimer.singleShot(3000, self.pane.refresh_on_wake)
        except Exception:
            pass
        return super().nativeEvent(event_type, message)

    def hideEvent(self, event):
        if hasattr(self, "dock"):
            self.dock.remove()
        super().hideEvent(event)
