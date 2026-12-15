"""Draft-only rendering. Never register native windows, shortcuts or tray icons."""
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .compact import QuotaChip, ToolButton
from .formatting import reset_countdown
from .i18n import tr
from .orbit import Dial, Item, placement
from .quota_paint import paint_pair, ui_font
from .quota_view import brief, pair_quotas, service_pairs
from .taskstrip import Shell, layout


def transparent_grab(widget):
    pixmap = QPixmap(widget.size())
    pixmap.fill(Qt.transparent)
    widget.render(pixmap, QPoint(), QRegion(), QWidget.DrawChildren)
    return pixmap


class DisplayPreview(QWidget):
    def __init__(self, editor, owner, canvas, select):
        super().__init__(editor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.editor, self.select = editor, select
        self.bar = canvas(self)
        self.bar.hide()
        self.bar.owner, self.bar.pane = owner, owner.usage
        self.bar.service_images = owner.bar.service_images
        self.controller = SimpleNamespace(bar=self.bar)
        self.dial = Dial(self)
        self.dial.hide()
        self.dial.controller = self.controller
        self.dial.logo = QPixmap(str(Path(__file__).parent / 'assets/orbit.png'))
        self.dial.setFixedSize(60, 60)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.title = QLabel(tr('실시간 미리보기'))
        row.addWidget(self.title)
        row.addStretch()
        self.expanded = QCheckBox(tr('펼침'))
        self.expanded.setChecked(True)
        self.position = QComboBox()
        self.position.addItems([tr('왼쪽 위'), tr('위'), tr('오른쪽 위'), tr('왼쪽'), tr('중앙'),
                                tr('오른쪽'), tr('왼쪽 아래'), tr('아래'), tr('오른쪽 아래')])
        self.position.setCurrentIndex(4)
        self.scene = QComboBox()
        self.scene.addItems([tr('기본'), tr('앱이 많을 때'), tr('자동 숨김'), tr('전체 화면')])
        for widget in (self.expanded, self.position, self.scene):
            row.addWidget(widget)
        root.addLayout(row)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            'QScrollArea{border:0;background:#141e32;border-radius:10px}'
            'QScrollBar:horizontal{height:8px;background:#141e32;margin:0 5px}'
            'QScrollBar::handle:horizontal{background:#617590;border-radius:4px;min-width:32px}'
            'QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0}'
            'QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal{background:transparent}')
        self.hits = {}
        self.peek = None
        self.pinned = False
        self.image = QLabel()
        self.image.setMouseTracking(True)
        self.image.installEventFilter(self)
        self.image.setStyleSheet('background:transparent;padding:0')
        self.scroll.setWidget(self.image)
        root.addWidget(self.scroll)
        self.scenarios = QWidget()
        scene_row = QHBoxLayout(self.scenarios)
        scene_row.setContentsMargins(0, 0, 0, 0)
        for index in (0, 2, 3, 1):
            if index == 1:
                scene_row.addStretch()
            button = QPushButton(self.scene.itemText(index))
            button.setProperty('scenario', True)
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _, i=index: self.set_scene(i))
            self.scene.currentIndexChanged.connect(lambda k, i=index, b=button: b.setChecked(i == k))
            scene_row.addWidget(button)
        root.addWidget(self.scenarios)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setProperty('muted', True)
        root.addWidget(self.note)
        root.setSpacing(6)
        self.position.currentIndexChanged.connect(self.refresh)
        self.scene.currentIndexChanged.connect(self.refresh)
        self.expanded.toggled.connect(self.refresh)

    def set_scene(self, index):
        self.scene.setCurrentIndex(index)
        for button in self.scenarios.findChildren(QPushButton):
            button.setChecked(button.text() == self.scene.currentText())

    def eventFilter(self, watched, event):
        if watched is self.image:
            if event.type() in (QEvent.MouseMove, QEvent.MouseButtonPress):
                key = next((key for key, rect in self.hits.items() if rect.contains(event.position())), None)
                if event.type() == QEvent.MouseButtonPress:
                    self.pinned = bool(key and (key != self.peek or not self.pinned))
                    self.peek = key if self.pinned else None
                    self.refresh()
                elif not self.pinned and key != self.peek:
                    self.peek = key
                    self.refresh()
            elif event.type() == QEvent.Leave and not self.pinned and self.peek:
                self.peek = None
                self.refresh()
        return super().eventFilter(watched, event)

    def refresh_data(self, *_):
        if not self.isVisible():
            return
        pane = self.bar.pane
        signature = repr((pane.snapshots, pane.errors))
        if signature != getattr(self, '_last_data', None):
            self._last_data = signature
            self.refresh()

    def refresh(self, *_):
        if not self.isVisible():
            return
        editor, bar = self.editor, self.bar
        o = bar.options = editor.value()
        pane = bar.pane
        self.controller.services = service_pairs(pane.snapshots, pane.errors, {})
        mode = {1: 'orbit', 2: 'classic', 3: 'taskbar'}.get(editor.tabs.currentIndex(), o.surface_mode)
        view = getattr(editor, 'view', '')
        if editor.tabs.currentIndex() == 0 and view in ('classic', 'mini', 'capsule', 'tray'):
            mode = view
        tasks = mode == 'taskbar' or o.taskbar_enabled
        self.expanded.setVisible(mode == 'orbit')
        self.position.setVisible(mode == 'orbit')
        self.hits.clear()
        task_page = mode == 'taskbar'
        self.scene.setVisible(tasks and not task_page)
        self.scenarios.setVisible(task_page)
        self.note.setVisible(task_page)
        self.note.setText(tr('시계 옆 알림 영역 왼쪽에 표시합니다. Windows가 이 공간을 예약하지는 않습니다.')
                          if o.taskbar_style == 'dock' else tr('앱 사이에서 드래그 정렬'))
        self.title.setText(tr('실시간 미리보기') + ('  ·  ' + tr('사용 안 함') if (
            mode == 'taskbar' and o.surface_mode != 'taskbar' and not o.taskbar_enabled) else ''))
        width = max(320, self.scroll.width()-4)
        height = 150 if mode == 'orbit' else 54
        if tasks and mode != 'taskbar':
            height += 80
        elif mode == 'taskbar':
            height = min(286, max(132, self.window().height()//4))
        if mode == 'classic':
            bar.ensurePolished()
            bar.rebuild({})
            width = max(width, bar.width())
            height = max(height, bar.height()+4+(80 if tasks else 0))
        self.scroll.setFixedHeight(height+12)
        pix = QPixmap(width, height)
        pix.fill(QColor('#141e32'))
        with QPainter(pix) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setPen(QColor('#d2def3'))
            p.setFont(ui_font(12))
            if task_page:
                gradient = QLinearGradient(0, height, width, 0)
                gradient.setColorAt(0, QColor('#111d2d'))
                gradient.setColorAt(1, QColor('#294c69'))
                p.fillRect(pix.rect(), gradient)
            if mode == 'classic':
                p.drawPixmap(0, 2, transparent_grab(bar))
            elif mode == 'orbit':
                self.draw_orbit(p, width)
            elif mode in ('mini', 'capsule', 'tray'):
                pairs = []
                for key, snapshot in pane.snapshots.items():
                    if o.hide_unselected and o.mode == 'custom' and not any(
                            s.startswith(key + '/') for s in o.selected):
                        continue
                    pairs.extend(pair_quotas(key, snapshot, self.select(snapshot, key, o)))
                if mode == 'tray':
                    pair = min(pairs, key=lambda item: min(
                        (q.remaining_percent for q in (item.five, item.week)
                         if q and q.remaining_percent is not None), default=101), default=None)
                    icon = bar.owner.bar.compact.tray_icon(pair) if pair else bar.owner.windowIcon()
                    p.drawText(width-126, 33, '⌃')
                    p.drawPixmap(width-100, 14, icon.pixmap(24, 24))
                    p.drawText(width-60, 33, '10:24')
                else:
                    if mode == 'capsule':
                        pairs = [next((q for q in pairs if q.key == o.focus_key), pairs[0])] if pairs else []
                    self.draw_ribbon(p, pairs, width)
            if tasks:
                self.draw_taskbar(p, width, height)
        self.image.setPixmap(pix)
        self.image.setFixedSize(pix.size())
        self.updateGeometry()
        self.image.setToolTip(tr('안쪽 5h · 바깥 주간') if mode != 'classic' else '')
        self.scroll.horizontalScrollBar().setSingleStep(44)

    def draw_ribbon(self, p, pairs, width):
        x = 14
        p.setBrush(self.bar.colors()[1])
        p.setPen(self.bar.colors()[2])
        p.drawRoundedRect(0, 4, min(width-1, 116+126*len(pairs)), 46, 12, 12)
        for pair in pairs[:max(1, (width-108)//126)]:
            chip = QuotaChip(self.controller, pair, parent=self)
            chip.hide()
            chip.resize(126, 38)
            p.drawPixmap(x, 8, transparent_grab(chip))
            chip.deleteLater()
            x += 126
        symbols = ('next' if self.bar.options.surface_mode == 'capsule' else 'grid', 'tray', 'settings')
        for symbol in symbols:
            button = ToolButton(self.controller, symbol, '', self.refresh)
            button.setParent(self)
            button.hide()
            p.drawPixmap(x, 12, transparent_grab(button))
            button.deleteLater()
            x += 30

    def draw_orbit(self, p, width):
        o = self.bar.options
        keys = [k for k in o.orbit_order if k in o.orbit_services]
        area = QRect(0, 0, 940, 600)
        i = self.position.currentIndex()
        anchor = QRect((4, 440, 876)[i%3], (4, 270, 536)[i//3], 60, 60)
        rects = placement(anchor, area, len(keys), o.orbit_layout, o.orbit_numbers)[0] if (
            self.expanded.isChecked() and keys) else []
        bounds = QRect(anchor)
        for r in rects:
            bounds = bounds.united(r)
        scale = min(1, (width-10)/bounds.width(), 146/bounds.height())
        p.save()
        p.translate((width-bounds.width()*scale)*(i%3)/2, (150-bounds.height()*scale)*(i//3)/2)
        p.scale(scale, scale)
        p.translate(-bounds.topLeft())
        p.drawPixmap(anchor.topLeft(), transparent_grab(self.dial))
        for key, rect in zip(keys, rects, strict=False):
            item = Item(self, self, key)
            item.hide()
            item.resize(rect.size())
            p.drawPixmap(rect.topLeft(), transparent_grab(item))
            item.deleteLater()
        p.restore()

    def draw_taskbar(self, p, width, height):
        o = self.bar.options
        dock = o.taskbar_style == 'dock'
        keys = [key for key, box in self.editor.task_checks.items() if box.isChecked()]
        scene = self.scene.currentIndex()
        strip = QRect(0, height-42, width, 42)
        tray = width-98
        p.save()
        p.setFont(ui_font(12))
        p.setPen(QColor('#ebf2fc'))
        if scene < 2:
            p.fillRect(strip, QColor('#25324b'))
            p.drawLine(tray+8, height-19, tray+13, height-24)
            p.drawLine(tray+13, height-24, tray+18, height-19)
            p.drawEllipse(QPoint(tray+32, height-21), 4, 4)
            p.drawText(tray+46, height-17, '10:24')
            for x in range(16, tray-26 if scene == 1 and dock else 94, 34):
                p.setPen(Qt.NoPen)
                if x == 16:
                    p.setBrush(QColor('#5cc2fa'))
                    for dx in (0, 10):
                        for dy in (0, 10):
                            p.drawRect(x+dx, height-31+dy, 9, 9)
                elif x == 50:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor('#efc766'), 1.5))
                    p.drawRoundedRect(x, height-27, 18, 13, 3, 3)
                    p.drawLine(x+2, height-30, x+8, height-30)
                elif x == 84:
                    p.setPen(QPen(QColor('#65dcc8'), 1.4))
                    p.drawEllipse(x, height-30, 18, 18)
                    p.drawEllipse(x+6, height-30, 6, 18)
                    p.drawLine(x, height-21, x+18, height-21)
                else:
                    p.setBrush(QColor('#8493b0'))
                    p.drawRoundedRect(x, height-31, 20, 20, 4, 4)
        shell = Shell(strip, tray, tray if scene == 1 else 104, scene == 2, scene == 3)
        target = layout(QRect(0, 0, width, height), shell, len(keys), o) if dock else (
            QRect(116, height-35, 28, 28) if scene < 2 and keys else None)
        if target:
            size = target.height()
            for i, key in enumerate(keys):
                x = target.x()+i*(size+(o.dock_gap if dock else 12))
                self.hits[key] = QRectF(x, target.y(), size, size)
                paint_pair(p, self.hits[key], self.controller.services[key], self.bar)
                if not dock:
                    p.fillRect(x+9, height-5, 10, 3, QColor('#84b6ff'))
        else:
            p.setPen(QColor('#b2bfd6'))
            p.drawText(QPoint(12, height-56), self.scene.currentText() if keys else tr('선택 없음'))
        if self.peek in self.hits and height >= 150:
            pair = self.controller.services[self.peek]
            x = max(6, min(width-228, int(self.hits[self.peek].center().x())-110))
            y = max(3, target.top()-119)
            p.setPen(QColor('#54cfba'))
            p.setBrush(QColor('#151e2e'))
            p.drawRoundedRect(x, y, 220, 108, 12, 12)
            paint_pair(p, QRectF(x+10, y+10, 34, 34), pair, self.bar)
            p.setPen(QColor('#f4f8ff'))
            p.setFont(ui_font(13, True))
            p.drawText(x+60, y+31, pair.label+'  ·  '+(tr('잔량') if o.quota_display == 'remaining' else tr('사용량')))
            for j, (label, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
                top = y+68+j*24
                p.drawText(x+12, top, label)
                p.drawText(x+50, top, brief(pair, quota, o))
                p.drawText(x+104, top, reset_countdown(quota) if quota else '—')
        p.restore()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()
