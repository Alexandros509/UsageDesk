"""Floating service dial. All geometry uses screen-local Qt logical pixels."""
from math import atan2, cos, degrees, hypot, radians, sin
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QCursor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QApplication, QScrollArea, QWidget

from .i18n import tr
from .monitors import keep_on_screen, screen_id
from .quota_paint import SERVICE_COLORS, label_color, paint_pair, panel, service_image, ui_font
from .quota_view import brief, pair_tooltip, value


def position(point, area):
    rect = QRect(point.x(), point.y(), 60, 60)
    rect.moveTopLeft(keep_on_screen(rect, area))
    for gap, move, edge in (
        (rect.left() - area.left(), rect.moveLeft, area.left()),
        (area.right() - rect.right(), rect.moveRight, area.right()),
        (rect.top() - area.top(), rect.moveTop, area.top()),
        (area.bottom() - rect.bottom(), rect.moveBottom, area.bottom()),
    ):
        if gap < 10:
            move(edge)
    return rect.topLeft()


def placement(anchor, area, count, mode, numbers):
    """Return non-overlapping global item rects and optional scroll viewport."""
    center = anchor.center()
    dx = 1 if center.x() < area.center().x() else -1
    dy = 1 if center.y() < area.center().y() else -1
    wall = min(anchor.left()-area.left(), area.right()-anchor.right()) < 80
    edge = min(anchor.top()-area.top(), area.bottom()-anchor.bottom()) < 80
    if mode == 'auto':
        mode = 'fan' if wall == edge else 'vertical' if wall else 'horizontal'
    modes = list(dict.fromkeys((mode, 'vertical' if wall else 'horizontal', 'vertical', 'horizontal')))
    for compact in (False, True):
        for style in modes:
            w, h = (154 if style in numbers and not compact else 46), 46
            rects = []
            if style == 'fan':
                # A 64 px radius leaves 11 px between the dial and each icon.
                # Turn inward at screen edges and widen only for text cards.
                corner = wall and edge
                mid = degrees(atan2(dy if edge else 0, dx)) if wall else (
                    90 if anchor.center().y()-area.top() < 87 else -90)
                step = min(60, 90 / max(1, count-1)) if corner else 60
                start = mid - step*(count-1)/2
                rx = max(64, w+10)
                ry = 64
                if corner:
                    rx, ry = max(140, w*1.8), 140
                for i in range(count):
                    angle = radians(start+i*step)
                    item = QRect(0, 0, w, h)
                    item.moveCenter(center + QPoint(round(rx*cos(angle)), round(ry*sin(angle))))
                    rects.append(item)
            else:
                horizontal = style == 'horizontal'
                strip = QRect(0, 0, count*(w+6)-6 if horizontal else w, h if horizontal else count*(h+6)-6)
                strip.moveCenter(center + (QPoint(0, dy*(40+h//2)) if horizontal else QPoint(dx*(40+w//2), 0)))
                strip.moveTopLeft(keep_on_screen(strip, area))
                rects = [QRect(strip.x() + (i*(w+6) if horizontal else 0),
                               strip.y() + (0 if horizontal else i*(h+6)), w, h) for i in range(count)]
            if all(area.contains(r) and not r.intersects(anchor)
                   and not any(r.adjusted(-3,-3,3,3).intersects(q) for q in rects[:i])
                   for i, r in enumerate(rects)):
                return rects, None
    viewport = QRect(0, 0, 70, min(count*52, area.height()))
    viewport.moveCenter(center + QPoint(dx*76, 0))
    viewport.moveTopLeft(keep_on_screen(viewport, area))
    if viewport.intersects(anchor):
        viewport = QRect(area.x(), area.y(), area.width(), area.height())
        if dy > 0:
            viewport.setTop(anchor.bottom()+1)
        else:
            viewport.setBottom(anchor.top()-1)
    return [QRect(viewport.x(), viewport.y()+i*52, 46, 46) for i in range(count)], viewport


class Preview(QWidget):
    def __init__(self, orbit):
        super().__init__(orbit, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.controller = orbit.controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.rows = []

    def display(self, rows, anchor):
        self.rows = rows
        area = self.parentWidget().screen().availableGeometry()
        self.resize(268, 39 + len(rows)*33)
        rect = self.rect()
        rect.moveCenter(anchor.center() + QPoint(0, (1 if anchor.center().y() < area.center().y() else -1)
                                                * (40 + rect.height()//2)))
        self.move(keep_on_screen(rect, area))
        self.show()
        self.update()

    def paintEvent(self, event):
        bar = self.controller.bar
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            light = bar.colors()[1].lightness() >= 128
            p.setPen(QColor('#a2b5ca' if light else '#344055'))
            p.setBrush(QColor('#fbfdff' if light else '#111927'))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5), 14, 14)
            p.setFont(ui_font(12))
            p.setPen(QColor('#506581' if light else '#abbed1'))
            p.drawText(14, 21, tr('잔량') if bar.options.quota_display == 'remaining' else tr('사용량'))
            for i, text in enumerate(('5h', '7d')):
                p.drawText(QRect(123+i*67, 3, 67, 27), Qt.AlignCenter, text)
            for i, pair in enumerate(self.rows):
                y = 30+i*33
                p.drawPixmap(QRect(13, y+3, 23, 23), service_image(bar, pair))
                p.setPen(label_color(pair.provider, bar.options, light=light))
                p.setFont(ui_font(14, True))
                p.drawText(44, y+20, pair.label)
                p.setPen(QColor('#192c40' if light else '#f2f6ff'))
                if pair.snapshot is None:
                    p.setFont(ui_font(12))
                    p.drawText(QRect(119, y, 140, 29), Qt.AlignCenter,
                               tr('연결 필요'))
                else:
                    for j, q in enumerate((pair.five, pair.week)):
                        p.drawText(QRect(123+j*67, y, 67, 29), Qt.AlignCenter, brief(pair, q, bar.options))


class Item(QAbstractButton):
    def __init__(self, parent, orbit, key):
        super().__init__(parent)
        self.controller = orbit.controller
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: orbit.detail(key))
        self.refresh()

    def refresh(self):
        pair = self.controller.services[self.key]
        self.setToolTip(pair_tooltip(pair, self.controller.bar.options))
        self.setAccessibleName(self.toolTip())
        self.update()

    def paintEvent(self, event):
        bar = self.controller.bar
        pair = self.controller.services[self.key]
        panel(self, 23 if self.width() == 46 else 14)
        with QPainter(self) as p:
            paint_pair(p, QRectF(4, 4, 38, 38), pair, bar)
            if self.width() > 46:
                fg, bg, _ = bar.colors()
                p.setPen(label_color(pair.provider, bar.options, light=bg.lightness() >= 128))
                p.setFont(ui_font(12, True))
                p.drawText(47, 18, pair.label)
                p.setPen(fg)
                p.setFont(ui_font(12))
                p.drawText(47, 35, '  '.join(brief(pair, q, bar.options) for q in (pair.five, pair.week)))
            if self.underMouse() or self.hasFocus():
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor(SERVICE_COLORS[pair.provider]), 2))
                r = 22 if self.width() == 46 else 13
                p.drawRoundedRect(self.rect().adjusted(1,1,-1,-1), r, r)


class Expansion(QWidget):
    def __init__(self, orbit):
        super().__init__(orbit, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        options = orbit.controller.bar.options
        keys = orbit.keys()
        anchor = orbit.geometry()
        rects, viewport = placement(anchor, orbit.screen().availableGeometry(), len(keys),
                                    options.orbit_layout, options.orbit_numbers)
        bounds = QRect(anchor)
        for rect in ([viewport] if viewport else rects):
            bounds = bounds.united(rect)
        self.setGeometry(bounds)
        self.anchor = anchor.translated(-bounds.topLeft())
        parent = self
        origin = bounds.topLeft()
        if viewport:
            scroll = QScrollArea(self)
            scroll.setGeometry(viewport.translated(-origin))
            parent = QWidget()
            parent.setFixedSize(46, 52*len(keys))
            scroll.setWidget(parent)
            origin = viewport.topLeft()
        for key, rect in zip(keys, rects, strict=True):
            Item(parent, orbit, key).setGeometry(rect.translated(-origin))

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.drawPixmap(self.anchor, self.parentWidget().grab())

    def hideEvent(self, event):
        self.parentWidget().expansion = None
        self.deleteLater()

    def mousePressEvent(self, event):
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)


class Dial(QWidget):
    def paintEvent(self, event):
        bar = self.controller.bar
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.scale(.6, .6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#0b1426'))
            p.drawEllipse(QRectF(0, 0, 100, 100))
            p.drawPixmap(QRect(20,20,60,60), self.logo)
            step = 360 // len(bar.options.orbit_order)
            span = step - 10
            for i, key in enumerate(bar.options.orbit_order):
                if key not in bar.options.orbit_services or key not in self.controller.services:
                    continue
                pair = self.controller.services[key]
                for radius, quota in ((43, pair.week), (34.6, pair.five)):
                    if quota is None and (pair.snapshot or (key == 'grok' and radius < 40)):
                        continue
                    rect = QRectF(50-radius, 50-radius, radius*2, radius*2)
                    start = 90 + span/2 - i*step
                    color = QColor(SERVICE_COLORS[key])
                    track = QColor(color)
                    track.setAlpha(66)
                    amount = value(pair, quota, bar.options)
                    # One stroke keeps the translucent track from thickening the fill.
                    brush = QBrush(track if not amount or amount < 0 else color)
                    if amount is not None and 0 < amount < 100:
                        gradient = QConicalGradient(rect.center(), start - step)
                        edge = (step - span/100 * amount) / 360
                        gradient.setColorAt(edge - .001, track)
                        gradient.setColorAt(edge + .001, color)
                        brush = QBrush(gradient)
                    p.setPen(QPen(brush, 7, Qt.SolidLine, Qt.FlatCap))
                    p.drawArc(rect, round(start * 16), -span*16)

            extra = sum('.' in k and k.split('.')[0] in bar.options.orbit_services for k in self.controller.services)
            if extra:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor('#202936'))
                p.drawRoundedRect(47,47,31,20,8,8)
                p.setPen(QColor('white'))
                p.drawText(QRect(47,47,31,20),Qt.AlignCenter,'+'+str(extra))


class Orbit(Dial):
    def __init__(self, controller):
        # Windows can hide an owned tool while Qt still reports it visible.
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint |
                         Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.controller = controller
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(60, 60)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName('UsageDesk')
        self.logo = QPixmap(str(Path(__file__).parent / 'assets/orbit.png'))
        self.preview = Preview(self)
        self.expansion = self.press = self.zone = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.show_preview)

    def keys(self):
        opts = self.controller.bar.options
        return [k for base in opts.orbit_order if base in opts.orbit_services
                for k in self.controller.services if k.split('.')[0] == base]

    def restore(self):
        self.collapse()
        settings = self.controller.bar.store.settings
        screen = next((s for s in QApplication.screens() if screen_id(s) == settings.value('orbit_screen')),
                      QApplication.primaryScreen())
        if not screen:
            return
        area = screen.availableGeometry()
        offset = settings.value('orbit_offset')
        point = area.topLeft() + offset if isinstance(offset, QPoint) else area.bottomRight() - QPoint(83, 83)
        self.move(position(point, area))

    def refresh(self):
        self.update()
        if self.expansion:
            if any(i.key not in self.keys() for i in self.expansion.findChildren(Item)):
                self.collapse()
                return
            self.expansion.update()
            for item in self.expansion.findChildren(Item):
                item.refresh()
        if self.preview.isVisible():
            self.show_preview()

    def show_preview(self):
        if self.zone is None or self.expansion or self.press is not None or not self.controller.bar.options.orbit_hover:
            self.preview.hide()
            return
        rows = [self.controller.services[k] for k in self.keys() if '.' not in k and self.zone in ('all', k)]
        if rows:
            self.preview.display(rows, self.geometry())

    def enterEvent(self, event):
        self.mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.zone = None
        self.timer.stop()
        self.preview.hide()

    def mouseMoveEvent(self, event):
        point = event.globalPosition().toPoint()
        if self.press is not None:
            if not self.dragging and (point-self.press).manhattanLength() < QApplication.startDragDistance():
                return
            self.dragging = True
            screen = QApplication.screenAt(point) or self.screen()
            self.move(position(point-self.offset, screen.availableGeometry()))
            return
        x, y = event.position().x()-30, event.position().y()-30
        order = self.controller.bar.options.orbit_order
        step = 360 // len(order)
        key = order[int((degrees(atan2(y,x))+90+step/2)%360//step)]
        zone = key if hypot(x,y) >= 18 and key in self.keys() else 'all'
        if zone != self.zone:
            self.zone = zone
            self.timer.start(130 if self.preview.isVisible() else 350)

    def mousePressEvent(self, event):
        self.leaveEvent(event)
        if event.button() == Qt.RightButton:
            self.controller.bar.settings_dialog()
        elif event.button() == Qt.LeftButton:
            self.press = event.globalPosition().toPoint()
            self.offset = event.position().toPoint()
            self.dragging = False

    def mouseReleaseEvent(self, event):
        if self.press is None or event.button() != Qt.LeftButton:
            return
        self.press = None
        if self.dragging:
            store = self.controller.bar.store
            screen = QApplication.screenAt(self.geometry().center()) or self.screen()
            store.settings.setValue('orbit_screen', screen_id(screen))
            store.settings.setValue('orbit_offset', self.pos()-screen.availableGeometry().topLeft())
            try:
                store.sync()
            except OSError:
                self.controller.bar.owner.statusBar().showMessage(tr('표시 설정을 저장할 수 없습니다.'))
        elif self.expansion:
            self.collapse()
        elif self.keys():
            self.expansion = Expansion(self)
            self.expansion.show()
        else:
            self.controller.bar.settings_dialog()

    def detail(self, key):
        self.collapse()
        self.controller.show_popup('service:'+key, QCursor.pos())

    def collapse(self):
        self.leaveEvent(None)
        if self.expansion:
            self.expansion.close()

    def hideEvent(self, event):
        self.collapse()
