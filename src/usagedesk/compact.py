"""Compact quota surfaces sharing the existing snapshots, selections and display rules."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .applog import AppLog
from .formatting import (
    PROVIDER_NAMES,
    display_percent,
    limit_shape,
    percentage_text,
    reset_countdown,
    resolve_limit_color_hex,
)
from .i18n import tr
from .monitors import screen_id
from .shapes import paint_double_gauge

SERVICES = {'claude': 'Claude', 'codex': 'Codex', 'antigravity': 'Gemini', 'grokbot': 'Grok'}
BAR_MODES = ('orbit', 'classic', 'mini', 'capsule', 'tray', 'taskbar')


def ui_font(size, bold=False):
    font = QFont('Segoe UI')
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return font


def panel(widget, radius):
    fg, bg, border = widget.controller.bar.colors()
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(border, 1))
    painter.setBrush(bg)
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)
    painter.end()


class ToolButton(QPushButton):
    def __init__(self, controller, symbol, label, action):
        super().__init__()
        self.controller, self.symbol = controller, symbol
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(28, 30)
        self.clicked.connect(action)

    def paintEvent(self, event):
        fg, _, border = self.controller.bar.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.hasFocus() or self.isDown():
            p.setPen(QPen(fg, 1) if self.hasFocus() else Qt.NoPen)
            p.setBrush(border)
            p.drawRoundedRect(QRectF(1, 2, 26, 26), 7, 7)
        p.translate(14, 15)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(fg, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.symbol == 'grid':
            for x in (-7, 1.5):
                for y in (-7, 1.5):
                    p.drawRoundedRect(QRectF(x, y, 5.5, 5.5), 1.4, 1.4)
        elif self.symbol == 'next':
            p.drawPolyline([QPointF(-2, -5), QPointF(3, 0), QPointF(-2, 5)])
        elif self.symbol == 'tray':
            p.drawLine(0, -7, 0, 2)
            p.drawPolyline([QPointF(-4, -2), QPointF(0, 2), QPointF(4, -2)])
            p.drawPolyline([QPointF(-7, 3), QPointF(-7, 6), QPointF(7, 6), QPointF(7, 3)])
        elif self.symbol == 'open':
            p.drawPolyline([QPointF(-1, -5), QPointF(-6, -5), QPointF(-6, 6),
                            QPointF(5, 6), QPointF(5, 1)])
            p.drawLine(-1, 1, 6, -6)
            p.drawPolyline([QPointF(0, -6), QPointF(6, -6), QPointF(6, 0)])
        else:
            for x, y in ((-3, -4), (3, 4)):
                p.drawLine(-7, y, x - 2, y)
                p.drawLine(x + 2, y, 7, y)
                p.drawEllipse(QPointF(x, y), 2, 2)


def brief(pair, quota, options):
    number = value(pair, quota, options)
    if number is None:
        return '—'
    if 0 < number < 1:
        return '<1%'
    if 99 < number < 100:
        return '>99%'
    return f'{number:.0f}%'


@dataclass(frozen=True)
class QuotaPair:
    key: str
    provider: str
    label: str
    five: object = None
    week: object = None
    extras: tuple = ()
    snapshot: object = None
    status: str = ''


def pair_quotas(provider, snapshot, limits, status=''):
    """Pair only the same account/pool; keep model limits and credits as extras."""
    pools = {}
    for quota in limits:
        pool = snapshot.quota_groups.get(quota.key, 'account') if provider == 'antigravity' else 'account'
        row = pools.setdefault(pool, {'five': None, 'week': None, 'extras': []})
        slot = ('five' if quota.window_seconds == 18000 else
                'week' if quota.window_seconds == 604800
                and limit_shape(quota, provider) not in ('rounded_square', 'chamfered_square') else None)
        if slot and row[slot] is None:
            row[slot] = quota
        else:
            row['extras'].append(quota)
    if not pools:
        pools['account'] = {'five': None, 'week': None, 'extras': []}
    result = []
    for pool, row in pools.items():
        label = PROVIDER_NAMES[provider]
        if provider == 'antigravity' and pool != 'account':
            quota = row['five'] or row['week'] or row['extras'][0]
            label += ' · ' + quota.label.rsplit(' · ', 1)[0]
        result.append(QuotaPair(f'{provider}:{pool}', provider, label, row['five'], row['week'],
                                tuple(row['extras']), snapshot, status))
    return result


def service_pairs(pane):
    """Independent of classic bar filtering. Never substitute CLI data for Cursor."""
    result = {}
    for provider, label in SERVICES.items():
        snapshot = pane.snapshots.get(provider)
        status = pane.cards[provider][0].text() if provider in pane.cards else ''
        if provider == 'grokbot' and (snapshot is None or pane.errors.get(provider) in {
                'AUTH_REQUIRED', 'LOCAL_AUTH_MISSING', 'INVALID_SESSION', 'STORAGE_ERROR'}):
            snapshot = None
            status = tr('사용량에서 Cursor를 다시 연결하세요.')
        limits = snapshot.limits if snapshot else []
        if provider == 'antigravity':
            limits = [q for q in limits if q.label.split(' · ')[0].casefold() == 'gemini']
        pair = pair_quotas(provider, snapshot, limits, status)[0]
        if provider == 'grokbot':
            pair = replace(pair, five=None, extras=())
        result[provider] = replace(pair, key='service:' + provider, label=label)
    return result


def service_image(bar, pair):
    return bar.service_images['grok' if pair.key == 'service:grokbot' else pair.provider]


def value(pair, quota, options):
    return None if quota is None else display_percent(quota, options, provider=pair.provider, snapshot=pair.snapshot)


def percent(pair, quota, options):
    return '—' if quota is None else percentage_text(quota, options, pair.provider, pair.snapshot)


def pair_tooltip(pair, options):
    mode = tr('잔량') if options.quota_display == 'remaining' else tr('사용량')
    lines = [pair.label, mode]
    for period, quota in (('5h', pair.five), ('7d', pair.week)):
        if quota is None:
            lines.append(f'{period} · ' + tr('한도 미제공'))
        else:
            lines.append(f'{period} · {percent(pair, quota, options)} · {reset_countdown(quota)}')
    for quota in pair.extras:
        lines.append(f'{quota.label} · {percentage_text(quota, options, pair.provider, pair.snapshot)}')
    if pair.status:
        lines.append(pair.status)
    return '\n'.join(lines)


def paint_pair(painter, rect, pair, bar):
    foreground, _, border = bar.colors()
    def color(quota, default):
        if quota is None:
            return QColor(default)
        options = bar.options
        return QColor(resolve_limit_color_hex(
            quota, pair.provider, pair.snapshot,
            color_mode='mono' if options.theme == 'mono' else options.ring_color_mode,
            custom_colors={'5h': options.color_5h, '7d': options.color_7d,
                           'model': options.color_model, 'extra': options.color_extra},
            mono_hex=foreground.name(),
        ))
    paint_double_gauge(
        painter, QRectF(rect), value(pair, pair.five, bar.options), value(pair, pair.week, bar.options),
        five_present=pair.five is not None, week_present=pair.week is not None,
        five_color=color(pair.five, '#63d9bc'), week_color=color(pair.week, '#a3b8f5'),
        track_color=border, image=service_image(bar, pair),
    )
    painter.setPen(foreground)


class QuotaChip(QAbstractButton):
    def __init__(self, controller, pair, *, expanded=False, parent=None):
        super().__init__(parent)
        self.controller, self.pair, self.expanded = controller, pair, expanded
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(68 if expanded else 38)
        if expanded:
            self.setMinimumWidth(200)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.setFixedWidth(126)
        self.setCursor(Qt.PointingHandCursor)
        self.update_pair(pair)

    def update_pair(self, pair):
        self.pair = pair
        self.setToolTip(pair_tooltip(pair, self.controller.bar.options))
        self.setAccessibleName(self.toolTip())
        self.update()

    def paintEvent(self, _event):
        bar = self.controller.bar
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        fg, bg, border = bar.colors()
        if self.underMouse() or self.hasFocus():
            painter.setPen(QPen(border, 1))
            painter.setBrush(bg.lighter(120))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 7, 7)
        side = 50 if self.expanded else 34
        paint_pair(painter, QRectF(3, (self.height() - side) / 2, side, side), self.pair, bar)
        left = side + 10
        named = bar.options.provider_names or self.expanded
        muted = QColor(fg)
        muted.setAlpha(184)
        if named:
            painter.setFont(ui_font(13 if self.expanded else 11, True))
            painter.setPen(fg if self.expanded else muted)
            name = self.pair.label
            if not self.expanded and ' · ' in name:
                name = name.split(' · ', 1)[1]
            label = painter.fontMetrics().elidedText(name, Qt.ElideRight, self.width() - left - 4)
            painter.drawText(QRect(left, 3 if self.expanded else 0, self.width()-left, 18),
                             Qt.AlignVCenter, label)
        quotas = (self.pair.five, self.pair.week)
        if not self.expanded:
            painter.setFont(ui_font(13, True))
            top = 17 if named else 9
            for i, q in enumerate(quotas):
                painter.setPen(fg if q else muted)
                painter.drawText(QRect(left + i*41, top, 39, 20), Qt.AlignCenter,
                                 brief(self.pair, q, bar.options))
            painter.setPen(QPen(border, 1))
            painter.drawLine(left+40, top+5, left+40, top+15)
            return
        col = (self.width() - left) // 2
        for i, q in enumerate(quotas):
            x = left + i*col
            painter.setPen(muted)
            painter.setFont(ui_font(11))
            painter.drawText(QRect(x, 23, 24, 20), Qt.AlignVCenter, ('5h', '7d')[i])
            painter.setPen(fg)
            painter.setFont(ui_font(14, True))
            painter.drawText(QRect(x+24, 23, col-24, 20), Qt.AlignVCenter,
                             percent(self.pair, q, bar.options))
            painter.setPen(muted)
            painter.setFont(ui_font(11))
            reset = reset_countdown(q) if q else tr('한도 미제공')
            painter.drawText(QRect(x, 44, col-2, 19), Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(reset, Qt.ElideRight, col-3))


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


class QuotaContent(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setAttribute(Qt.WA_StyledBackground)
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(12, 12, 12, 12)
        self.rows.setSpacing(5)
        self.keys = None

    def paintEvent(self, _event):
        painter = QPainter(self)
        if not isinstance(self.window(), QuotaPopup):
            painter.fillRect(self.rect(), self.controller.bar.colors()[1])

    def refresh(self, pairs, *, details=False):
        bar = self.controller.bar
        fg, _, _ = bar.colors()
        self.setStyleSheet(f'QLabel {{color:{fg.name()}; background:transparent; font-size:12px;}}')
        signature = (tuple(repr(p) for p in pairs), bar.options, details)
        if signature == self.keys:
            return
        self.keys = signature
        clear_layout(self.rows)
        heading = QLabel((tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량'))
                         + ' · ' + tr('안쪽 5h · 바깥 주간'))
        heading.setWordWrap(True)
        self.rows.addWidget(heading)
        if not pairs:
            label = QLabel(tr('연결된 서비스가 없습니다. 사용량 창에서 계정을 연결하세요.'))
            label.setWordWrap(True)
            self.rows.addWidget(label)
        for pair in pairs:
            chip = QuotaChip(self.controller, pair, expanded=True, parent=self)
            chip.clicked.connect(lambda checked=False, key=pair.key: self.controller.show_popup(key))
            self.rows.addWidget(chip)
            if details:
                for quota in pair.extras:
                    label = QLabel(f'{quota.label} · {percentage_text(quota, bar.options, pair.provider, pair.snapshot)}')
                    label.setWordWrap(True)
                    self.rows.addWidget(label)
                if pair.status:
                    label = QLabel(pair.status)
                    label.setWordWrap(True)
                    self.rows.addWidget(label)
        holder = QWidget()
        footer = QHBoxLayout(holder)
        footer.setContentsMargins(0, 4, 0, 0)
        if details:
            footer.addWidget(ToolButton(self.controller, 'grid', tr('전체 서비스'),
                                        lambda: self.controller.show_popup()))
        footer.addStretch()
        footer.addWidget(ToolButton(self.controller, 'open', tr('사용량 열기'),
                                    lambda: self.open_view(False)))
        footer.addWidget(ToolButton(self.controller, 'settings', tr('표시 설정'),
                                    lambda: self.open_view(True)))
        self.rows.addWidget(holder)
        for index in range(self.rows.count()):
            self.rows.itemAt(index).widget().show()

    def open_view(self, settings):
        if self.controller.popup:
            self.controller.popup.hide()
        if settings:
            self.controller.bar.settings_dialog()
        else:
            self.controller.bar.owner.open_tab(0)


class QuotaPopup(QWidget):
    def __init__(self, controller):
        super().__init__(controller.bar.owner, Qt.Popup | Qt.FramelessWindowHint)
        self.controller = controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.key = None
        self.anchor = QPoint()
        self.setWindowTitle('UsageDesk')
        root = QVBoxLayout(self)
        root.setContentsMargins(9, 9, 9, 9)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setStyleSheet('QScrollArea { background:transparent; border:none; }')
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QuotaContent(controller)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll)
        self.setFixedWidth(368)
        self.content.setAutoFillBackground(False)

    def paintEvent(self, event):
        panel(self, 16)

    def refresh(self):
        pairs = self.controller.pairs
        if self.key and self.key.startswith('service:'):
            pairs = list(self.controller.services.values())
        if self.key:
            selected = [p for p in pairs if p.key == self.key]
            if selected:
                pairs = selected
            else:
                self.key = None
        self.content.refresh(pairs, details=bool(self.key))
        self.content.adjustSize()
        area = (QApplication.screenAt(self.anchor) or self.screen()).availableGeometry()
        self.setFixedHeight(min(max(130, self.content.sizeHint().height() + 20), area.height() - 24))


class CompactRibbon(QWidget):
    def __init__(self, controller):
        super().__init__(controller.bar.owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.controller = controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(tr('UsageDesk · 미니 표시'))
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(5, 3, 5, 3)
        self.row.setSpacing(2)
        self.signature = None
        self.chips = []
        self.drag_offset = None

    def refresh(self):
        c, bar = self.controller, self.controller.bar
        pairs = c.pairs
        capsule = bar.options.surface_mode == 'capsule'
        if capsule and pairs:
            pairs = [c.focused_pair()]
        screen = bar.target_screen()
        maximum = screen.availableGeometry().width() - 24
        slots = max(1, (maximum - 120) // 128)
        hidden = len(pairs) > slots
        pairs = pairs[:slots]
        signature = (tuple(p.key for p in pairs), capsule, hidden, bar.options.provider_names)
        if signature != self.signature:
            self.signature = signature
            clear_layout(self.row)
            self.chips = []
            grip = QLabel()
            grip.setFixedWidth(13)
            grip.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.row.addWidget(grip)
            for pair in pairs:
                chip = QuotaChip(c, pair, parent=self)
                chip.clicked.connect(lambda checked=False, key=pair.key: c.show_popup(key, self.mapToGlobal(QPoint(0, 0))))
                self.chips.append(chip)
                self.row.addWidget(chip)
            if not pairs:
                button = QPushButton(tr('계정 연결'))
                button.clicked.connect(lambda: bar.owner.open_tab(0))
                self.row.addWidget(button)
            spacer = QWidget()
            spacer.setFixedWidth(6)
            self.row.addWidget(spacer)
            for symbol, tip, callback in (
                ('next' if capsule else 'grid', tr('다음 서비스') if capsule else tr('전체 서비스'),
                 c.cycle_focus if capsule else lambda: c.show_popup(point=self.pos())),
                ('tray', tr('트레이 한 칸으로 접기'), bar.tray_only),
                ('settings', tr('표시 설정'), bar.settings_dialog),
            ):
                self.row.addWidget(ToolButton(c, symbol, tip, callback))
            # Children added to an already visible parent are shown asynchronously;
            # include them before measuring the newly selected display mode.
            for index in range(self.row.count()):
                self.row.itemAt(index).widget().show()
        for chip, pair in zip(self.chips, pairs, strict=True):
            chip.update_pair(pair)
        # QWidget.sizeHint can retain the previous mode's empty layout cache.
        self.row.invalidate()
        self.setFixedSize(min(maximum, self.row.sizeHint().width()), 46)
        self.reposition()

    def paintEvent(self, _event):
        panel(self, 20 if self.controller.bar.options.surface_mode == 'capsule' else 14)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        fg, _, border = self.controller.bar.colors()
        fg.setAlpha(115)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fg)
        for x in (9, 13):
            for y in (18, 23, 28):
                painter.drawEllipse(QPointF(x, y), 1, 1)
        painter.setPen(border)
        painter.drawLine(self.width()-98, 12, self.width()-98, 34)

    def reposition(self):
        bar = self.controller.bar
        area = bar.target_screen().availableGeometry()
        saved = bar.store.position()
        if bar.options.placement in ('top', 'bottom') or saved is None:
            point = QPoint(area.right() - self.width() - 8,
                           area.top() + 8 if bar.options.placement == 'top' else area.bottom() - self.height() - 8)
        else:
            point = saved
        self.move(max(area.left(), min(point.x(), area.right() - self.width() + 1)),
                  max(area.top(), min(point.y(), area.bottom() - self.height() + 1)))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.pos()
        elif event.button() == Qt.RightButton:
            self.controller.bar.owner.tray_menu.popup(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.drag_offset is not None:
            self.drag_offset = None
            try:
                screen = QApplication.screenAt(self.frameGeometry().center())
                if screen:
                    options = replace(self.controller.bar.options, monitor_mode='last', monitor_id=screen_id(screen),
                                      placement='floating')
                    self.controller.bar.store.save(options)
                    self.controller.bar.options = options
                self.controller.bar.store.save_position(self.pos())
            except OSError:
                self.setToolTip(tr('미니바 위치를 저장할 수 없습니다.'))


def set_taskbar_identity(hwnd, provider):
    """Per-window AUMID gives each service a native, independently grouped button."""
    from win32com.propsys import propsys, pscon

    store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(f'UsageDesk.Quota.{provider}'))
    # These live quota windows have no independent persistent launcher.
    store.SetValue(pscon.PKEY_AppUserModel_PreventPinning, propsys.PROPVARIANTType(True))
    store.Commit()


class ServiceWindow(QWidget):
    def __init__(self, controller, provider):
        super().__init__(None, Qt.Window)
        self.controller, self.provider = controller, provider
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setWindowTitle('UsageDesk · ' + PROVIDER_NAMES[provider])
        self.resize(380, 230)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QuotaContent(controller)
        self.scroll.setWidget(self.content)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.scroll)
        self.disposing = False
        self.thumbnail = None
        self.first = None
        if QApplication.platformName() == 'windows':
            try:
                set_taskbar_identity(int(self.winId()), provider)
                from .thumbnail import Thumbnail
                self.thumbnail = Thumbnail(int(self.winId()))
            except Exception:
                self.disposing = True
                self.close()
                self.deleteLater()
                raise

    def refresh(self, pairs):
        self.content.refresh(pairs, details=True)
        self.setWindowIcon(self.controller.icon(pairs[0]))
        self.first = first = pairs[0]
        if self.thumbnail:
            self.thumbnail.invalidate()
        self.setWindowTitle(f'UsageDesk · {first.label} · '
                            f'5h {percent(first, first.five, self.controller.bar.options)} / '
                            f'7d {percent(first, first.week, self.controller.bar.options)}')

    def nativeEvent(self, event_type, message):
        if (getattr(self, 'thumbnail', None) and self.first
                and self.thumbnail.handle(message, self.first, self.controller)):
            return True, 0
        return super().nativeEvent(event_type, message)

    def closeEvent(self, event):
        if self.disposing or getattr(self.controller.bar.owner, 'quitting', False):
            event.accept()
        else:
            event.ignore()
            self.showMinimized()


class CompactSurfaces(QObject):
    def __init__(self, bar, select_limits):
        super().__init__(bar)
        self.bar, self.select_limits = bar, select_limits
        self.pairs = []
        self.orbit = None
        self.services = {}
        self.ribbon = None
        self.popup = None
        self.windows = {}
        self.last_signature = None
        self.taskbar_error = False
        self.mode = None
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        bar.destroyed.connect(self.shutdown)

    def collect(self):
        pairs = []
        for provider in PROVIDER_NAMES:
            snapshot = self.bar.pane.snapshots.get(provider)
            session = self.bar.pane.sessions.get(provider)
            if snapshot is None and getattr(session, 'tokens', None) is None:
                continue
            if self.bar.options.hide_unselected and self.bar.options.mode == 'custom' and not any(
                    key.startswith(provider + '/') for key in self.bar.options.selected):
                continue
            limits = self.select_limits(snapshot, provider, self.bar.options)
            status = self.bar.pane.cards[provider][0].text() if provider in self.bar.pane.cards else ''
            pairs.extend(pair_quotas(provider, snapshot, limits, status))
        return pairs

    def focused_pair(self):
        return next((p for p in self.pairs if p.key == self.bar.options.focus_key), self.pairs[0])

    def icon(self, pair):
        icon = QIcon()
        for size in (16, 24, 32, 48, 64):
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            paint_pair(painter, QRectF(0, 0, size, size), pair, self.bar)
            painter.end()
            icon.addPixmap(pixmap)
        return icon

    def tray_icon(self, pair):
        icon = QIcon()
        remaining = min((q.remaining_percent for q in (pair.five, pair.week)
                         if q and q.remaining_percent is not None), default=101)
        for size in (16, 24, 32, 48):
            pixmap = self.bar.owner.windowIcon().pixmap(size, size)
            if remaining <= 20 and not pixmap.isNull():
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor('#ef4444' if remaining <= 10 else '#f59e0b'))
                dot = size * .3
                painter.drawEllipse(QRectF(size - dot, 0, dot, dot))
                painter.end()
            icon.addPixmap(pixmap)
        return icon

    def refresh(self):
        if getattr(self.bar.owner, 'quitting', False):
            return
        self.pairs = self.collect()
        self.services = service_pairs(self.bar.pane)
        signature = (repr(self.pairs), repr(self.services), self.bar.options, int(datetime.now(UTC).timestamp()) // 60,
                     bool(getattr(self.bar.owner, 'tray', None)))
        if signature == self.last_signature:
            return
        self.last_signature = signature
        mode = self.bar.options.surface_mode
        if self.bar.options.tray_mode:
            mode = 'tray'
        if mode != self.mode:
            self.mode = mode
            if self.popup:
                self.popup.hide()
        if self.popup and self.popup.isVisible():
            self.popup.refresh()
        if self.ribbon:
            if mode in ('mini', 'capsule'):
                self.ribbon.refresh()
            else:
                self.ribbon.hide()
        tray = getattr(self.bar.owner, 'tray', None)
        if tray:
            if mode == 'tray' and self.pairs:
                # A single service supplies the icon; independent pools are never averaged.
                pair = min(self.pairs, key=lambda p: min(
                    (q.remaining_percent for q in (p.five, p.week) if q and q.remaining_percent is not None), default=101))
                tray.setIcon(self.tray_icon(pair))
                tray.setToolTip('UsageDesk\n' + pair_tooltip(pair, self.bar.options))
            else:
                tray.setIcon(self.bar.owner.windowIcon())
                tray.setToolTip(tr('UsageDesk · 클릭하여 사용량 확인'))
        if self.orbit:
            if mode != 'orbit':
                self.orbit.hide()
            else:
                self.orbit.refresh()
        if mode == 'taskbar' or self.bar.options.taskbar_enabled:
            self.sync_taskbar()
            if self.taskbar_error and tray:
                tray.setToolTip(tr('작업 표시줄 버튼을 만들 수 없습니다. 트레이 메뉴에서 표시 방식을 바꿔 주세요.'))
        else:
            self.close_taskbar()
            self.taskbar_error = False

    def show(self):
        self.last_signature = None
        self.refresh()
        mode = self.bar.options.surface_mode
        if self.bar.options.tray_mode or mode in ('tray', 'taskbar'):
            self.bar.hide()
            # A saved tray-only mode must not strand the app if Explorer has no tray.
            if not getattr(self.bar.owner, 'tray_available', True) and not self.windows:
                self.bar.owner.open_tab(0)
            return
        if mode == 'orbit':
            from .orbit import Orbit
            self.bar.hide()
            if self.orbit is None:
                self.orbit = Orbit(self)
            self.orbit.collapse()
            self.orbit.restore()
            self.orbit.show()
            self.orbit.raise_()
        if mode in ('mini', 'capsule'):
            self.bar.hide()
            if self.ribbon is None:
                self.ribbon = CompactRibbon(self)
            self.ribbon.refresh()
            self.ribbon.show()
            self.ribbon.raise_()

    def show_popup(self, key=None, point=None):
        if isinstance(key, bool):
            key = None
        self.refresh()
        if self.popup is None:
            self.popup = QuotaPopup(self)
        if point is None and self.popup.isVisible():
            point = self.popup.anchor
        self.popup.key = key
        tray = getattr(self.bar.owner, 'tray', None)
        if point is None:
            point = tray.geometry().topLeft() if tray and not tray.geometry().isEmpty() else QCursor.pos()
        screen = QApplication.screenAt(point) or self.bar.target_screen()
        area = screen.availableGeometry()
        self.popup.setFixedWidth(min(368, max(250, area.width() - 16)))
        self.popup.anchor = point
        self.popup.refresh()
        y = point.y() - self.popup.height() - 6
        if y < area.top() and self.ribbon and self.ribbon.isVisible():
            y = self.ribbon.frameGeometry().bottom() + 7
        self.popup.move(max(area.left(), min(point.x(), area.right() - self.popup.width() + 1)),
                        max(area.top(), min(y, area.bottom() - self.popup.height() + 1)))
        self.popup.show()
        self.popup.raise_()

    def cycle_focus(self):
        if not self.pairs:
            return
        index = self.pairs.index(self.focused_pair())
        key = self.pairs[(index + 1) % len(self.pairs)].key
        options = replace(self.bar.options, focus_key=key)
        try:
            self.bar.store.save(options)
        except OSError:
            if self.ribbon:
                self.ribbon.setToolTip(tr('표시 설정을 저장할 수 없습니다.'))
            return
        self.bar.options = options
        self.last_signature = None
        self.refresh()

    def sync_taskbar(self):
        by_provider = {}
        selected = self.bar.options.taskbar_services
        for provider, pair in self.services.items():
            connected = (provider in self.bar.pane.snapshots or
                         getattr(self.bar.pane.sessions.get(provider), 'tokens', None) is not None)
            if provider in selected or ('auto' in selected and connected):
                by_provider[provider] = [pair]
        for provider in list(self.windows):
            if provider not in by_provider:
                self.dispose_window(provider)
        if self.taskbar_error:
            return
        for provider, pairs in by_provider.items():
            if provider not in self.windows:
                try:
                    window = ServiceWindow(self, provider)
                except Exception as exc:
                    self.close_taskbar()
                    self.taskbar_error = True
                    AppLog.warning('Display', f'Taskbar service windows unavailable: {type(exc).__name__}')
                    tray = getattr(self.bar.owner, 'tray', None)
                    if tray:
                        tray.setToolTip(tr('작업 표시줄 버튼을 만들 수 없습니다. 트레이 메뉴에서 표시 방식을 바꿔 주세요.'))
                    owner = self.bar.owner
                    if hasattr(owner, 'statusBar'):
                        owner.statusBar().showMessage(tr('작업 표시줄 버튼을 만들 수 없습니다. 트레이 메뉴에서 표시 방식을 바꿔 주세요.'))
                    return
                self.windows[provider] = window
                window.refresh(pairs)
                window.showMinimized()
            else:
                self.windows[provider].refresh(pairs)

    def dispose_window(self, provider):
        window = self.windows.pop(provider)
        window.disposing = True
        window.close()
        window.deleteLater()

    def close_taskbar(self):
        for provider in list(self.windows):
            self.dispose_window(provider)

    def shutdown(self, *_):
        self.close_taskbar()
        for widget in (self.ribbon, self.popup, self.orbit):
            if widget is not None:
                try:
                    widget.hide()
                except RuntimeError:
                    pass  # The QObject parent may already have destroyed the surface.
