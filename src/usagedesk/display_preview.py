"""Draft-only rendering. Never register native windows, shortcuts or tray icons."""
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer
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
from .taskstrip import Shell, layout, paint_backplate, paint_usage


def transparent_grab(widget):
    ratio = widget.devicePixelRatioF()
    pixmap = QPixmap(widget.size()*ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    widget.render(pixmap, QPoint(), QRegion(), QWidget.DrawChildren)
    return pixmap


def wrap_items(items, width):
    """Preserve provider groups and the three action icons at normal text size."""
    groups = []
    for item in items:
        kind = item[1]
        if not groups or kind not in ('detail', 'settings', 'menu'):
            groups.append([])
        groups[-1].append(item)
    rows = [[]]
    x = 28
    for group in groups:
        length = sum(item[0].width() for item in group)
        if rows[-1] and x + length > width-8:
            rows.append([])
            x = 28
        for item in group:
            rect = QRect(item[0])
            if x+rect.width() > width-8 and rows[-1]:
                rows.append([])
                x = 28
            rect.moveLeft(x)
            rows[-1].append((rect, *item[1:]))
            x += rect.width()
        x += 6
    return rows


class DisplayPreview(QWidget):
    def __init__(self, editor, owner, canvas, select):
        super().__init__(editor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.editor, self.select = editor, select
        editor.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        editor.tabs.setMinimumHeight(86)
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
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.title, 1)
        row.setSpacing(6)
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
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.resize_timer = QTimer(self, singleShot=True, interval=0)
        self.resize_timer.timeout.connect(self.refresh)
        self.scroll.viewport().installEventFilter(self)
        editor.installEventFilter(self)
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
        self.image.setStyleSheet('background:transparent;padding:0;margin:0;border:0')
        self.image.setAlignment(Qt.AlignLeft | Qt.AlignTop)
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
        if event.type() == QEvent.Resize and watched in (self.editor, self.scroll.viewport()):
            self.resize_timer.start()
        if watched is getattr(self, 'image', None):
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
        overview = view == 'services'
        visible = set(o.active_modes) if overview else {mode}
        tasks = 'taskbar' in visible or ('taskbar' in o.active_modes and self.window().height() >= 560)
        self.expanded.setVisible('orbit' in visible)
        self.position.setVisible('orbit' in visible)
        self.hits.clear()
        task_page = mode == 'taskbar'
        self.note.setText(tr('시계 옆 알림 영역 왼쪽에 표시합니다. Windows가 이 공간을 예약하지는 않습니다.')
                          if o.taskbar_style == 'dock' else tr('앱 사이에서 드래그 정렬'))
        disabled = not visible if overview else mode not in o.active_modes
        self.title.setText(tr('실시간 미리보기') + ('  ·  ' + tr('사용 안 함') if disabled else ''))
        width = max(1, self.scroll.viewport().width()-2)
        if width < 100:
            return
        short = self.window().height() < 680
        self.note.setVisible(task_page and not short)
        self.scene.setVisible(tasks and (not task_page or short))
        self.scenarios.setVisible(task_page and not short)
        self.editor.task_columns.setDirection(
            QHBoxLayout.TopToBottom if width < 680 else QHBoxLayout.LeftToRight)
        for column in range(2):
            self.editor.task_columns.setStretch(column, int(width >= 680))
        self.editor.style_row.setDirection(
            QHBoxLayout.TopToBottom if width < 480 else QHBoxLayout.LeftToRight)
        self.editor.style_box.setMinimumHeight(256 if width < 480 else 156)
        self.editor.style_box.updateGeometry()
        self.rows = []
        pairs = []
        if visible.intersection(('mini', 'capsule', 'tray')):
            for key, snapshot in pane.snapshots.items():
                if o.hide_unselected and o.mode == 'custom' and not any(
                        s.startswith(key + '/') for s in o.selected):
                    continue
                pairs.extend(pair_quotas(key, snapshot, self.select(snapshot, key, o)))
        if 'classic' in visible:
            bar.ensurePolished()
            bar.rebuild({})
            self.rows = wrap_items(bar.items, width) if bar.width() > width else [bar.items]
        slots = max(1, (width-112)//126)
        ribbons = [pairs[i:i+slots] for i in range(0, len(pairs), slots)] or [[]]
        focus = [next((q for q in pairs if q.key == o.focus_key), pairs[0])] if pairs else []
        # Reserve the footer, a scrollable settings row and any preview controls.
        available = max(44, editor.height()-214
                        - (50 if editor.mode_bar.isVisible() else 0)
                        - (78 if self.scenarios.isVisible() else 0))
        self.orbit_height = min(142 if short or overview else 196, available-2)
        height = (bar.height()+7)*len(self.rows)
        if 'orbit' in visible:
            height += self.orbit_height
        if 'mini' in visible:
            height += 54*len(ribbons)
        if 'capsule' in visible:
            height += 54
        if 'tray' in visible and not tasks:
            height += 54
        if overview and editor.height() >= 430:
            available = min(available, editor.height()-340)
        if task_page:
            height = min(286, max(202, self.window().height()//4), max(100, available-2))
        elif tasks:
            height += 80
        height = max(54, height)
        self.scroll.setFixedHeight(min(height+2, available))
        ratio = self.devicePixelRatioF()
        pix = QPixmap(QSize(width, height)*ratio)
        pix.setDevicePixelRatio(ratio)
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
                p.fillRect(QRect(0, 0, width, height), gradient)
            p.save()
            if 'orbit' in visible:
                self.draw_orbit(p, width)
                p.translate(0, self.orbit_height)
            if 'classic' in visible:
                original = bar.items, bar.program_separator, bar.width()
                for row in self.rows:
                    if bar.width() > width or len(self.rows) > 1:
                        bar.items = row
                        bar.program_separator = None
                        bar.setFixedWidth(width)
                    p.drawPixmap(0, 3, transparent_grab(bar))
                    p.translate(0, bar.height()+7)
                bar.items, bar.program_separator, original_width = original
                bar.setFixedWidth(original_width)
            for key, lines in (('mini', ribbons), ('capsule', [focus])):
                if key in visible:
                    for i, line in enumerate(lines):
                        p.save()
                        self.draw_ribbon(p, line, width, i == len(lines)-1, key)
                        p.restore()
                        p.translate(0, 54)
            if not visible:
                p.drawText(QRect(0, 0, width, height), Qt.AlignCenter, tr('사용 안 함'))
            p.restore()
            if tasks:
                self.draw_taskbar(p, width, height)
            if 'tray' in visible:
                pair = min(pairs, key=lambda item: min(
                    (q.remaining_percent for q in (item.five, item.week)
                     if q and q.remaining_percent is not None), default=101), default=None)
                icon = bar.owner.bar.compact.tray_icon(pair) if pair else bar.owner.windowIcon()
                if not tasks:
                    p.drawLine(width-126, height-25, width-121, height-30)
                    p.drawLine(width-121, height-30, width-116, height-25)
                    p.drawText(width-60, height-21, '10:24')
                    p.drawPixmap(width-100, height-40, icon.pixmap(24, 24))
                elif self.scene.currentIndex() < 2:
                    p.drawPixmap(width-78, height-33, icon.pixmap(24, 24))
        self.image.setPixmap(pix)
        self.image.setFixedSize(width, height)
        self.updateGeometry()
        self.image.setToolTip(tr('안쪽 5h · 바깥 주간') if mode != 'classic' else '')
        if task_page:
            scroll = self.scroll.verticalScrollBar()
            scroll.setValue(scroll.maximum())

    def draw_ribbon(self, p, pairs, width, last, mode):
        x = 14
        p.setBrush(self.bar.colors()[1])
        p.setPen(self.bar.colors()[2])
        p.drawRoundedRect(0, 4, min(width-1, 116+126*len(pairs)), 46, 12, 12)
        for pair in pairs:
            chip = QuotaChip(self.controller, pair, parent=self)
            chip.hide()
            chip.resize(126, 38)
            p.drawPixmap(x, 8, transparent_grab(chip))
            chip.deleteLater()
            x += 126
        if not last:
            return
        symbols = ('next' if mode == 'capsule' else 'grid', 'tray', 'settings')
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
        scale = min(1, (width-10)/bounds.width(), (self.orbit_height-10)/bounds.height())
        p.save()
        p.translate(5+(width-10-bounds.width()*scale)*(i%3)/2,
                    5+(self.orbit_height-10-bounds.height()*scale)*(i//3)/2)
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
            if not (getattr(self.editor, 'view', '') == 'tray' or getattr(self.editor, 'view', '') == 'services' and 'tray' in o.active_modes):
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
            raised = dock and not strip.intersects(target)
            if raised:
                paint_backplate(p, target.adjusted(-4, -3, 4, 3))
            for i, key in enumerate(keys):
                x = target.x()+i*(size+(o.dock_gap if dock else 12))
                self.hits[key] = QRectF(x, target.y(), size, size)
                paint_pair(p, self.hits[key], self.controller.services[key], self.bar, raised=raised)
                if not dock:
                    p.fillRect(x+9, height-5, 10, 3, QColor('#84b6ff'))
        else:
            p.setPen(QColor('#b2bfd6'))
            p.drawText(QPoint(12, height-56), self.scene.currentText() if keys else tr('선택 없음'))
        if self.peek in self.hits and target.top() < 118:
            pair = self.controller.services[self.peek]
            p.setPen(QColor('#f4f8ff'))
            single_line = target.top() < 68
            p.drawText(12, 15 if single_line else 23, pair.label)
            for j, (label, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
                countdown = reset_countdown(quota) if quota else '—'
                x, y = (106+j*178, 15) if single_line else (12, 42+j*18)
                p.drawText(x, y, f'{label}   {brief(pair, quota, o)}    {countdown}')
        elif self.peek in self.hits:
            pair = self.controller.services[self.peek]
            x = max(6, min(width-228, int(self.hits[self.peek].center().x())-110))
            y = max(3, target.top()-119)
            p.translate(x, y)
            paint_usage(p, pair, self.bar)
        p.restore()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()
