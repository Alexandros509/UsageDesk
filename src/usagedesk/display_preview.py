"""Draft-only rendering. Never register native windows, shortcuts or tray icons."""
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .compact import QuotaChip, ToolButton
from .i18n import tr
from .orbit import Dial, Item, placement
from .quota_paint import paint_pair, ui_font
from .quota_view import pair_quotas, service_pairs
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
        self.image = QLabel()
        self.image.setStyleSheet('background:transparent;padding:0')
        self.scroll.setWidget(self.image)
        root.addWidget(self.scroll)
        root.setSpacing(6)
        self.position.currentIndexChanged.connect(self.refresh)
        self.scene.currentIndexChanged.connect(self.refresh)
        self.expanded.toggled.connect(self.refresh)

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
        tasks = mode == 'taskbar' or o.taskbar_enabled
        self.expanded.setVisible(mode == 'orbit')
        self.position.setVisible(mode == 'orbit')
        self.scene.setVisible(tasks)
        self.title.setText(tr('실시간 미리보기') + ('  ·  ' + tr('사용 안 함') if (
            mode == 'taskbar' and o.surface_mode != 'taskbar' and not o.taskbar_enabled) else ''))
        width = max(320, self.scroll.width()-4)
        height = 150 if mode == 'orbit' else 54
        if tasks and mode != 'taskbar':
            height += 80
        elif mode == 'taskbar':
            height = 96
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
                p.setBrush(QColor('#6898e0' if x == 16 else '#8493b0'))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(x, height-31, 20, 20, 4, 4)
        shell = Shell(strip, tray, tray if scene == 1 else 104, scene == 2, scene == 3)
        target = layout(QRect(0, 0, width, height), shell, len(keys), o) if dock else (
            QRect(116, height-35, 28, 28) if scene < 2 and keys else None)
        if target:
            size = target.height()
            for i, key in enumerate(keys):
                x = target.x()+i*(size+(o.dock_gap if dock else 12))
                paint_pair(p, QRectF(x, target.y(), size, size), self.controller.services[key], self.bar)
                if not dock:
                    p.fillRect(x+9, height-5, 10, 3, QColor('#84b6ff'))
        else:
            p.setPen(QColor('#b2bfd6'))
            p.drawText(QPoint(12, height-56), self.scene.currentText() if keys else tr('선택 없음'))
        p.restore()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()
