"""Compact quota surfaces sharing the existing snapshots, selections and display rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPen, QPixmap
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
    percentage_text,
    reset_countdown,
)
from .i18n import tr
from .monitors import choose_screen, keep_on_screen, screen_id
from .quota_paint import label_color, paint_pair, panel, ui_font
from .quota_view import (
    brief,
    display_pairs,
    filtered_services,
    pair_tooltip,
    percent,
    reading_key,
    service_pairs,
    snapshot_key,
)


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
            self.setFixedWidth(276 if controller.bar.options.provider_names else 194)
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
        muted = QColor(fg)
        muted.setAlpha(184)
        quotas = (self.pair.five, self.pair.week)
        if not self.expanded:
            if bar.options.provider_names:
                name = self.pair.label.split(' · ', 1)[-1]
                painter.setFont(ui_font(12, True))
                painter.setPen(label_color(self.pair.provider, bar.options, light=bg.lightness() >= 128))
                painter.drawText(QRect(left, 0, 78, 20), Qt.AlignVCenter,
                                 painter.fontMetrics().elidedText(name, Qt.ElideRight, 78))
                painter.setPen(muted)
                painter.setFont(ui_font(11))
                painter.drawText(QRect(left, 19, 78, 18), Qt.AlignVCenter,
                                 tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량'))
                left += 82
            for i, q in enumerate(quotas):
                x = left + i*75
                painter.setPen(border)
                painter.drawLine(x, 5, x, 33)
                accent = QColor(fg)
                if bar.options.theme != 'mono':
                    dark = bg.lightness() < 128
                    accent = QColor(('#7de6ca', '#b5c5ff')[i] if dark else ('#006652', '#3949a5')[i])
                tint = QColor(accent)
                tint.setAlpha(32)
                painter.setPen(Qt.NoPen)
                painter.setBrush(tint)
                painter.drawRoundedRect(QRectF(x+5, 2, 22, 17), 4, 4)
                painter.setPen(accent)
                painter.setFont(ui_font(12, True))
                painter.drawText(QRect(x+5, 0, 22, 20), Qt.AlignCenter, ('5h', '7d')[i])
                painter.setPen(fg if q else muted)
                painter.setFont(ui_font(14, True))
                painter.drawText(QRect(x+26, 0, 43, 20), Qt.AlignVCenter | Qt.AlignRight,
                                 brief(self.pair, q, bar.options))
                painter.setPen(muted)
                painter.setFont(ui_font(11))
                reset = reset_countdown(q) if q and q.reset_at_utc else '—'
                painter.drawText(QRect(x+4, 19, 67, 18), Qt.AlignCenter,
                                 painter.fontMetrics().elidedText(reset, Qt.ElideRight, 67))
            return
        painter.setFont(ui_font(13, True))
        painter.setPen(label_color(self.pair.provider, bar.options, light=bg.lightness() >= 128))
        label = painter.fontMetrics().elidedText(self.pair.label, Qt.ElideRight, self.width() - left - 4)
        painter.drawText(QRect(left, 3, self.width()-left, 18), Qt.AlignVCenter, label)
        col = (self.width() - left) // 2
        column_width = col - 14
        divider = left + col - 2
        painter.setPen(border)
        painter.drawLine(divider, 26, divider, 59)
        align = Qt.AlignVCenter | Qt.AlignRight
        for i, q in enumerate(quotas):
            x = left + i * (col + 12)
            painter.setPen(muted)
            painter.setFont(ui_font(11))
            painter.drawText(QRect(x, 23, 24, 20), Qt.AlignVCenter, ('5h', '7d')[i])
            painter.setPen(fg)
            painter.setFont(ui_font(14, True))
            painter.drawText(QRect(x+24, 23, column_width-24, 20), align,
                             percent(self.pair, q, bar.options))
            painter.setPen(muted)
            painter.setFont(ui_font(11))
            reset = reset_countdown(q) if q else tr('한도 미제공')
            painter.drawText(QRect(x, 44, column_width, 19), align,
                             painter.fontMetrics().elidedText(reset, Qt.ElideRight, column_width))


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
        signature = (tuple((p, reading_key(p.snapshot)) for p in pairs), bar.options, details)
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
            chip.clicked.connect(lambda checked=False, key=pair.key: self.controller.show_popup(
                key, source=getattr(self.controller.popup, 'source', 'tray')))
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
    WIDTH = 320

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
        self.setFixedWidth(self.WIDTH)
        self.content.setAutoFillBackground(False)

    def paintEvent(self, event):
        panel(self, 16)

    def refresh(self):
        pairs = self.controller.pairs if getattr(self, 'source', 'tray') == 'capsule' else self.controller.tray_pairs
        if self.key and self.key.startswith('service:'):
            source = self.controller.task_services if getattr(self, 'source', '') == 'taskbar' else self.controller.services
            pairs = list(source.values())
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
    def __init__(self, controller, mode):
        self.mode = mode
        super().__init__(controller.bar.owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.controller = controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(tr('UsageDesk · 집중 캡슐'))
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(5, 3, 5, 3)
        self.row.setSpacing(2)
        self.signature = None
        self.chips = []
        self.drag_offset = None

    def refresh(self):
        c, bar = self.controller, self.controller.bar
        pairs = [c.focused_pair()] if c.pairs else []
        maximum = self.ribbon_screen().availableGeometry().width() - 24
        signature = (tuple(p.key for p in pairs), bar.options.provider_names)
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
                chip.clicked.connect(lambda checked=False, key=pair.key: c.show_popup(key, self.mapToGlobal(QPoint(0, 0)), 'capsule'))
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
                ('next', tr('다음 서비스'), c.cycle_focus),
                ('tray', tr('집중 캡슐만 트레이로 접기'), c.fold_capsule),
                ('settings', tr('표시 설정'), bar.settings_dialog),
            ):
                if symbol == 'tray' and not getattr(bar.owner, 'tray_available', True):
                    continue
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
        panel(self, 20)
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

    def ribbon_screen(self):
        bar = self.controller.bar
        identifier = bar.store.settings.value(self.mode+'_screen', '')
        return choose_screen(bar.screens(), bar.primary_screen(), 'last', identifier,
                             bar.store.ribbon_position(self.mode), bar.target_screen())

    def reposition(self):
        if self.drag_offset is not None:
            return
        bar = self.controller.bar
        area = self.ribbon_screen().availableGeometry()
        saved = bar.store.ribbon_position(self.mode)
        offset = bar.store.settings.value(self.mode+'_offset')
        if isinstance(offset, QPoint):
            saved = area.topLeft() + offset
        placement = getattr(bar.options, self.mode+'_placement')
        if bar.options.enabled_modes is None and not bar.store.settings.contains(self.mode+'_placement'):
            placement = bar.options.placement
        if placement != 'floating' or saved is None:
            modes = bar.options.active_modes
            gap = 10
            if 'orbit' in modes and placement != 'top':
                gap += 84
            if placement == 'top' and 'classic' in modes:
                gap += bar.height()+12
            saved = QPoint(area.right()-self.width()-8, area.top()+gap if placement == 'top'
                           else area.bottom()-self.height()-gap)
        self.move(keep_on_screen(QRect(saved, self.size()), area))

    def save_location(self):
        bar = self.controller.bar
        screen = QApplication.screenAt(self.frameGeometry().center()) or self.ribbon_screen()
        area = screen.availableGeometry()
        self.move(keep_on_screen(self.geometry(), area))
        field = self.mode+'_placement'
        bar.store.save_ribbon(self.mode, screen_id(screen), self.pos()-area.topLeft(), self.pos())
        bar.options = replace(bar.options, **{field: 'floating'})
        editor = getattr(bar.owner, 'display_editor', None)
        if editor and hasattr(editor, 'ribbon_placements'):
            combo = editor.ribbon_placements[self.mode]
            if combo.currentData() == getattr(editor.baseline, field):
                combo.setCurrentIndex(combo.findData('floating'))
                editor.baseline = replace(editor.baseline, **{field: 'floating'})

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
                self.save_location()
            except OSError:
                self.setToolTip(tr('집중 캡슐 위치를 저장할 수 없습니다.'))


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
        self.setWindowTitle('UsageDesk · ' + PROVIDER_NAMES[provider.split('.')[0]])
        self.resize(330, 230)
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
        self.tray_pairs = []
        self.task_services = {}
        self.orbit = None
        self.services = {}
        self.ribbons = {}
        self.capsule_folded = False
        self.popup = None
        self.strip = None
        self.windows = {}
        self.last_signature = None
        self.taskbar_error = False
        self.mode = None
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        bar.destroyed.connect(self.shutdown)

    @property
    def ribbon(self):
        return self.ribbons.get(self.bar.options.surface_mode) or next(
            (w for w in self.ribbons.values() if w.isVisible()), None)

    def collect(self, statuses, authenticated):
        return display_pairs(self.bar.pane.snapshots, self.bar.options, self.select_limits,
                             statuses, authenticated)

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
        artwork = self.icon(pair)
        for size in (16, 24, 32, 48):
            pixmap = artwork.pixmap(size, size)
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

    def refresh(self, snapshot_state=None):
        if getattr(self.bar.owner, 'quitting', False):
            return
        pane = self.bar.pane
        if snapshot_state is None:
            snapshot_state = snapshot_key(pane.snapshots)
        statuses = {key: card[0].text() for key, card in pane.cards.items()}
        authenticated = tuple(key for key in PROVIDER_NAMES
                              if getattr(pane.sessions.get(key), 'tokens', None) is not None)
        signature = (snapshot_state, tuple(pane.errors.items()), tuple(statuses.items()), authenticated,
                     self.bar.options, int(datetime.now(UTC).timestamp()) // 60,
                     bool(getattr(self.bar.owner, 'tray', None)))
        if signature == self.last_signature:
            return
        self.pairs = self.collect(statuses, authenticated)
        self.tray_pairs = display_pairs(pane.snapshots, self.bar.options, self.select_limits,
                                        statuses, authenticated, 'tray')
        services = service_pairs(pane.snapshots, pane.errors, statuses)
        self.services = filtered_services(services, self.bar.options, 'orbit')
        self.task_services = filtered_services(services, self.bar.options, 'taskbar')
        book = getattr(pane, 'profiles', None)
        if book:
            self.pairs = book.ribbons('capsule', self.bar.options, self.select_limits, self.pairs)
            self.tray_pairs = book.ribbons('tray', self.bar.options, self.select_limits, self.tray_pairs)
            self.services = book.slots('orbit', self.bar.options, self.services)
            self.task_services = book.slots('taskbar', self.bar.options, self.task_services)
        self.last_signature = signature
        mode = self.bar.options.active_modes
        if mode != self.mode:
            self.mode = mode
            if "capsule" not in mode:
                self.capsule_folded = False
            if self.popup:
                self.popup.hide()
        if self.popup and self.popup.isVisible():
            self.popup.refresh()
        for key, ribbon in self.ribbons.items():
            if key in mode:
                ribbon.refresh()
            else:
                ribbon.hide()
        tray = getattr(self.bar.owner, 'tray', None)
        if tray:
            if 'tray' in mode and self.tray_pairs:
                # A single service supplies the icon; independent pools are never averaged.
                pair = min(book.tray_choice(self.tray_pairs) if book else self.tray_pairs, key=lambda p: min(
                    (q.remaining_percent for q in (p.five, p.week) if q and q.remaining_percent is not None), default=101))
                tray.setIcon(self.tray_icon(pair))
                tray.setToolTip('UsageDesk\n' + pair_tooltip(pair, self.bar.options))
            else:
                tray.setIcon(self.bar.owner.windowIcon())
                tray.setToolTip(tr('UsageDesk · 클릭하여 사용량 확인'))
        if self.orbit:
            if 'orbit' not in mode:
                self.orbit.hide()
            else:
                self.orbit.refresh()
        if 'taskbar' in mode:
            self.sync_taskbar(authenticated)
            if self.taskbar_error and tray:
                tray.setToolTip(tr('작업 표시줄 버튼을 만들 수 없습니다. 트레이 메뉴에서 표시 방식을 바꿔 주세요.'))
        else:
            self.close_taskbar()
            self.taskbar_error = False

    def show(self):
        self.last_signature = None
        self.refresh()
        modes = self.bar.options.active_modes
        if 'classic' not in modes:
            self.bar.hide()
        if 'orbit' in modes:
            from .orbit import Orbit
            if self.orbit is None:
                self.orbit = Orbit(self)
            if not self.orbit.isVisible():
                self.orbit.restore()
                self.orbit.show()
            else:
                self.orbit.collapse()
            self.orbit.raise_()
        if 'capsule' in modes and not self.capsule_folded:
            self.restore_capsule()
        if (not getattr(self.bar.owner, 'tray_available', True)
                and not set(modes).difference(('tray', 'taskbar'))
                and not self.windows and not (self.strip and self.strip.buttons)):
            self.bar.owner.open_tab(0)

    def fold_capsule(self):
        if not getattr(self.bar.owner, 'tray_available', True):
            return
        self.capsule_folded = True
        self.ribbons['capsule'].hide()

    def restore_capsule(self):
        if 'capsule' not in self.bar.options.active_modes:
            return
        self.capsule_folded = False
        if 'capsule' not in self.ribbons:
            self.ribbons['capsule'] = CompactRibbon(self, 'capsule')
        ribbon = self.ribbons['capsule']
        if not ribbon.isVisible():
            ribbon.refresh()
            ribbon.show()
        ribbon.raise_()

    def show_popup(self, key=None, point=None, source='tray'):
        if isinstance(key, bool):
            key = None
        self.refresh()
        if self.popup is None:
            self.popup = QuotaPopup(self)
        if point is None and self.popup.isVisible():
            point = self.popup.anchor
        if key and key.startswith('service:') and source == 'tray':
            source = 'orbit'
        self.popup.source = source
        self.popup.key = key
        tray = getattr(self.bar.owner, 'tray', None)
        if point is None:
            point = tray.geometry().topLeft() if tray and not tray.geometry().isEmpty() else QCursor.pos()
        screen = QApplication.screenAt(point) or self.bar.target_screen()
        area = screen.availableGeometry()
        self.popup.setFixedWidth(min(self.popup.WIDTH, max(250, area.width() - 16)))
        self.popup.anchor = point
        self.popup.refresh()
        y = point.y() - self.popup.height() - 6
        if y < area.top():
            source = next((r for r in self.ribbons.values() if r.isVisible()
                           and r.frameGeometry().contains(point)), None)
            y = (source.frameGeometry().bottom() if source else point.y()) + 7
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

    def sync_taskbar(self, authenticated):
        by_provider = {}
        selected = self.bar.options.taskbar_services
        for provider, pair in self.task_services.items():
            connected = pair.snapshot is not None or provider in authenticated
            if pair.provider in selected or ('auto' in selected and connected):
                by_provider[provider] = [pair]
        if self.bar.options.taskbar_style == 'dock':
            from .taskstrip import TaskStrip
            for provider in list(self.windows):
                self.dispose_window(provider)
            if self.strip is None:
                self.strip = TaskStrip(self)
            self.strip.sync(by_provider)
            self.taskbar_error = False
            return
        self.close_strip()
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

    def close_strip(self):
        if self.strip:
            from shiboken6 import isValid
            if not isValid(self.strip):
                self.strip = None
                return
            self.strip.timer.stop()
            self.strip.hide()
            self.strip.deleteLater()
            self.strip = None

    def close_taskbar(self):
        self.close_strip()
        for provider in list(self.windows):
            self.dispose_window(provider)

    def shutdown(self, *_):
        self.close_taskbar()
        if self.orbit is not None:
            self.orbit.hide()
            self.orbit.deleteLater()
            self.orbit = None
        for widget in (*self.ribbons.values(), self.popup):
            if widget is not None:
                try:
                    widget.hide()
                except RuntimeError:
                    pass  # The QObject parent may already have destroyed the surface.
