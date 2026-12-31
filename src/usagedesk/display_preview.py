"""Draft-only rendering. Never register native windows, shortcuts or tray icons."""
from datetime import UTC, datetime, timedelta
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
from .domain import QuotaLimit
from .formatting import reset_countdown
from .i18n import tr
from .orbit import Dial, Item, placement
from .quota_paint import label_color, paint_pair, ui_font
from .quota_view import (
    SERVICES,
    brief,
    display_pairs,
    filtered_services,
    service_pairs,
    snapshot_key,
)
from .rules.reading import Snapshot
from .taskstrip import Shell, layout, paint_backplate, paint_usage, usage_width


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


def preview_data(pane):
    """Keep sample readings out of the live model, history and notifications."""
    snapshots = dict(pane.snapshots)
    examples = []
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    for provider, numbers in zip(SERVICES, ((67, 87), (18, 33), (24, 51), (None, 42)), strict=True):
        if provider in snapshots or pane.sessions[provider].tokens is not None:
            continue
        examples.append(provider)
        limits = []
        for j, used in enumerate(numbers):
            if used is None:
                continue
            key = ('five_hour', 'seven_day')[j]
            label = ('5h', '7d')[j]
            if provider == 'antigravity':
                label = 'Gemini · ' + label
                key = ('agy/gemini-5h', 'agy/gemini-weekly')[j]
            if provider == 'grok':
                key = 'account'
            limits.append(QuotaLimit(key, label, used, now + timedelta(minutes=(81, 4921)[j]),
                                     (18000, 604800)[j]))
        snapshots[provider] = Snapshot(now, limits)
    return SimpleNamespace(snapshots=snapshots, cards=pane.cards, sessions=pane.sessions,
                           is_visually_refreshing=pane.is_visually_refreshing, errors=pane.errors,
                           tasks=pane.tasks), examples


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
        self.live = owner.usage
        self.drag = None
        self.anchor_ratio = None
        self.mode = 'classic'
        self.pick = QComboBox()
        self.pick.addItem(tr('전체 배치'), 'all')
        for key, title in editor.mode_names.items():
            self.pick.addItem(title, key)
        self.states = {}
        for key, labels, index in (
            ('tray', (tr('접힘'), tr('마우스 올림'), tr('클릭 펼침'), tr('서비스 상세')), 2),
            ('capsule', (tr('기본'), tr('마우스 올림'), tr('서비스 상세'), tr('트레이로 접기')), 0),
            ('orbit', (tr('접힘'), tr('중앙 호버'), tr('개별 호버'), tr('펼침')), 3),
        ):
            combo = QComboBox()
            combo.addItems(labels)
            combo.setCurrentIndex(index)
            self.states[key] = combo
        self.mode_buttons = QWidget()
        buttons = QHBoxLayout(self.mode_buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(4)
        for index in range(self.pick.count()):
            button = QPushButton(self.pick.itemText(index))
            button.setCheckable(True)
            button.setProperty('scenario', True)
            button.clicked.connect(lambda _, i=index: self.pick.setCurrentIndex(i))
            buttons.addWidget(button)
        self.pick.setAccessibleName(tr('미리보기 대상'))
        self.source = QLabel()
        self.source.setProperty('muted', True)
        self.source.setWordWrap(True)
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
        self.expanded.hide()
        for widget in (self.pick, *self.states.values(), self.position, self.scene):
            row.addWidget(widget)
        root.addLayout(row)
        root.addWidget(self.mode_buttons)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.resize_timer = QTimer(self, singleShot=True, interval=0)
        self.resize_timer.timeout.connect(self.refresh)
        self.scroll.viewport().installEventFilter(self)
        editor.installEventFilter(self)
        self.light = None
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
        root.addWidget(self.source)
        self.pick.currentIndexChanged.connect(self.change_target)
        for combo in self.states.values():
            combo.currentIndexChanged.connect(self.refresh)
        editor.period_mode.currentIndexChanged.connect(
            lambda: self.follow_mode(editor.period_mode.currentData()) if getattr(editor, 'view', '') == 'services' else None)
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
        self.position.currentIndexChanged.connect(self.reset_anchor)
        self.scene.currentIndexChanged.connect(self.refresh)
        self.expanded.toggled.connect(self.refresh)

    def reset_anchor(self):
        self.anchor_ratio = None
        self.refresh()

    def change_target(self):
        target = self.pick.currentData()
        if getattr(self.editor, 'view', '') == 'services' and target != 'all':
            self.editor.period_mode.setCurrentIndex(self.editor.period_mode.findData(target))
        self.refresh()

    def follow_mode(self, mode):
        if self.pick.currentData() != 'all':
            self.select_mode(mode)
        else:
            self.refresh()

    def select_mode(self, mode):
        self.pick.setCurrentIndex(self.pick.findData(mode))
        self.refresh()

    def set_scene(self, index):
        self.scene.setCurrentIndex(index)
        for button in self.scenarios.findChildren(QPushButton):
            button.setChecked(button.text() == self.scene.currentText())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and watched in (self.editor, self.scroll.viewport()):
            self.resize_timer.start()
        if watched is getattr(self, 'image', None):
            if event.type() == QEvent.MouseButtonPress:
                point = event.position().toPoint()
                if self.mode == 'orbit' and self.dial_rect.contains(point):
                    self.drag = point
                    return True
                if self.mode in ('tray', 'capsule', 'orbit'):
                    combo = self.states[self.mode]
                    match = next((k for k, rect in self.rows_hit.items() if rect.contains(point)), None)
                    if match:
                        self.detail_key = match
                        combo.setCurrentIndex(3 if self.mode == 'tray' else 2)
                        self.refresh()
                    elif self.mode == 'tray':
                        combo.setCurrentIndex(2 if combo.currentIndex() < 2 else 0)
                    elif self.mode == 'capsule':
                        combo.setCurrentIndex(0 if combo.currentIndex() else 2)
                    return True
            if self.drag is not None and event.type() in (QEvent.MouseMove, QEvent.MouseButtonRelease):
                point = event.position().toPoint()
                moved = (point-self.drag).manhattanLength() > 4
                if moved:
                    self.anchor_ratio = (max(0., min(1., point.x()/max(1, self.image.width()))),
                                         max(0., min(1., point.y()/max(1, self.image.height()))))
                if event.type() == QEvent.MouseButtonRelease:
                    self.drag = None
                    if not moved:
                        box = self.states['orbit']
                        box.setCurrentIndex(0 if box.currentIndex() == 3 else 3)
                self.refresh()
                return True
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
        pane = self.live
        signature = (snapshot_key(pane.snapshots), tuple(pane.errors.items()),
                     tuple(k for k, s in pane.sessions.items() if s.tokens is not None))
        if signature != getattr(self, '_last_data', None):
            self._last_data = signature
            self.refresh()

    def refresh_theme(self):
        self.resize_timer.start()

    def set_backdrop(self, light):
        if self.light == light:
            return
        self.light = light
        self.backdrop = '#e7eef7' if light else '#141e32'
        self.scroll.setStyleSheet(
            f'QScrollArea{{border:0;background:{self.backdrop};border-radius:10px}}'
            f'QScrollBar:horizontal{{height:8px;background:{self.backdrop};margin:0 5px}}'
            'QScrollBar::handle:horizontal{background:#617590;border-radius:4px;min-width:32px}'
            'QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0}'
            'QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal{background:transparent}')

    def refresh(self, *_):
        if not self.isVisible():
            return
        editor, bar = self.editor, self.bar
        o = bar.options = editor.value()
        self.set_backdrop(bar.colors()[1].lightness() >= 128)
        pane, examples = preview_data(self.live)
        bar.pane = pane
        self.source.setText((tr('예시 데이터') + ' · ' + ', '.join(SERVICES[k] for k in examples))
                            if examples else tr('현재 계정'))
        services = service_pairs(pane.snapshots, pane.errors, {})
        self.controller.services = filtered_services(services, o, 'orbit')
        self.task_services = filtered_services(services, o, 'taskbar')
        book = getattr(self.live, 'profiles', None)
        if book:
            pane.profiles = book
            self.controller.services = book.slots('orbit', o, self.controller.services)
            self.task_services = book.slots('taskbar', o, self.task_services)
        view = getattr(editor, 'view', '')
        mode = {1: 'orbit', 2: 'classic', 3: 'taskbar'}.get(editor.tabs.currentIndex(), view or o.surface_mode)
        multi = view in ('services', 'colors')
        wide = self.width() >= self.mode_buttons.sizeHint().width()+8 and self.window().height() >= 740
        self.mode_buttons.setVisible(multi and wide)
        self.pick.setVisible(multi and not wide)
        for i, button in enumerate(self.mode_buttons.findChildren(QPushButton)):
            button.setChecked(i == self.pick.currentIndex())
        if view in ('services', 'colors'):
            mode = self.pick.currentData()
        overview = mode == 'all'
        visible = set(o.active_modes) if overview else {mode}
        tasks = 'taskbar' in visible
        for k, box in self.states.items():
            box.setVisible(mode == k)
        self.position.setVisible(mode == 'orbit')
        if self.mode != mode:
            self.peek = self.drag = None
            self.pinned = False
        self.mode = mode
        self.rows_hit = {}
        self.hits.clear()
        self.dial_rect = QRect()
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
        connected = tuple(k for k, session in pane.sessions.items() if session.tokens is not None)
        pairs = display_pairs(pane.snapshots, o, self.select, {}, connected)
        tray_pairs = display_pairs(pane.snapshots, o, self.select, {}, connected, 'tray')
        if book:
            pairs = book.ribbons('capsule',o,self.select,pairs)
            tray_pairs = book.ribbons('tray',o,self.select,tray_pairs)
        if 'auto' in o.taskbar_services:
            live = set(self.live.snapshots) | set(connected)
            for k, box in editor.task_checks.items():
                box.blockSignals(True)
                box.setChecked(k in live)
                box.blockSignals(False)
            editor.show_periods()
        editor.sync_local()
        if 'classic' in visible:
            bar.ensurePolished()
            bar.rebuild({})
            self.rows = wrap_items(bar.items, width) if bar.width() > width else [bar.items]
        focus = [next((q for q in pairs if q.key == o.focus_key), pairs[0])] if pairs else []
        # Reserve the footer, a scrollable settings row and any preview controls.
        available = max(44, editor.height()-214
                        - (editor.mode_bar.sizeHint().height() + 12 if editor.mode_bar.isVisible() else 0)
                        - (78 if self.scenarios.isVisible() else 0))
        self.orbit_height = min(142 if short or overview else 196, available-2)
        height = (bar.height()+7)*len(self.rows)
        if 'orbit' in visible:
            height += self.orbit_height
        if 'capsule' in visible:
            height += 54
        if 'tray' in visible and not tasks:
            height += 54
        if overview and editor.height() >= 430:
            available = min(available, editor.height()-340)
        if getattr(editor, 'wide', False):
            available = max(140, editor.height()-290)
        if task_page:
            height = min(286, max(202, self.window().height()//4), max(100, available-2))
        elif tasks:
            height += 80
        if view == 'services' and task_page:
            height = min(height, 176)
        if mode in self.states:
            variant = self.states[mode].currentIndex()
            if mode == 'tray' and variant:
                height += self.panel_height(tray_pairs, variant == 2)
            if mode == 'capsule' and variant in (1, 2):
                height += 126
            if mode == 'orbit' and variant in (1, 2):
                height = max(height, self.panel_height(list(services.values()), variant == 1))
        height = max(54, height)
        self.scroll.setFixedHeight(min(height+2, available))
        ratio = self.devicePixelRatioF()
        pix = QPixmap(QSize(width, height)*ratio)
        pix.setDevicePixelRatio(ratio)
        pix.fill(QColor(self.backdrop))
        with QPainter(pix) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setPen(QColor('#344759' if self.light else '#d2def3'))
            p.setFont(ui_font(12))
            if task_page:
                gradient = QLinearGradient(0, height, width, 0)
                gradient.setColorAt(0, QColor('#f1f6fc' if self.light else '#111d2d'))
                gradient.setColorAt(1, QColor('#c8dfef' if self.light else '#294c69'))
                p.fillRect(QRect(0, 0, width, height), gradient)
            p.save()
            if 'orbit' in visible:
                self.draw_orbit(p, width)
                if mode == 'orbit' and variant in (1, 2):
                    rows = [self.controller.services[k] for k in o.orbit_order if k in o.orbit_services and k in self.controller.services]
                    p.save()
                    if width >= 440:
                        p.translate(0 if self.dial_rect.center().x() > width//2 else width-330, 0)
                        self.panel(p, rows, 330, variant == 1)
                    else:
                        self.panel(p, rows, width, variant == 1)
                    p.restore()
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
            if 'capsule' in visible:
                if mode == 'capsule' and variant == 3:
                    p.drawPixmap(width-70, 12, bar.owner.windowIcon().pixmap(24, 24))
                    p.drawText(10, 30, tr('클릭하여 집중 캡슐 복원'))
                else:
                    self.draw_capsule(p, focus, width)
                    if mode == 'capsule' and variant and focus:
                        p.translate(0, 55)
                        self.panel(p, focus, width, False)
            if not visible:
                p.drawText(QRect(0, 0, width, height), Qt.AlignCenter, tr('사용 안 함'))
            p.restore()
            if tasks:
                self.draw_taskbar(p, width, height)
            if 'tray' in visible:
                pair = min(tray_pairs, key=lambda item: min(
                    (q.remaining_percent for q in (item.five, item.week)
                     if q and q.remaining_percent is not None), default=101), default=None)
                if mode == 'tray' and variant:
                    self.panel(p, [pair] if variant == 1 and pair else tray_pairs, width, variant == 2)
                icon = bar.owner.bar.compact.tray_icon(pair) if pair else bar.owner.windowIcon()
                if not tasks:
                    p.drawLine(width-126, height-25, width-121, height-30)
                    p.drawLine(width-121, height-30, width-116, height-25)
                    p.drawText(width-60, height-21, '10:24')
                    p.drawPixmap(width-100, height-40, icon.pixmap(24, 24))
                elif overview or self.scene.currentIndex() < 2:
                    p.drawPixmap(width-78, height-33, icon.pixmap(24, 24))
        self.image.setPixmap(pix)
        self.image.setFixedSize(width, height)
        self.updateGeometry()
        self.image.setToolTip(tr('안쪽 5h · 바깥 주간') if mode != 'classic' else '')
        if task_page:
            scroll = self.scroll.verticalScrollBar()
            scroll.setValue(scroll.maximum())

    @staticmethod
    def panel_height(rows, listing):
        return 42 + 31*len(rows) if listing else 126

    def panel(self, p, rows, width, listing):
        if not rows:
            p.drawText(12, 26, tr('선택 없음'))
            return
        p.save()
        if not listing:
            pair = next((q for q in rows if q.key == getattr(self, 'detail_key', '')), rows[0])
            p.translate(max(4, width-usage_width(pair)-24), 6)
            paint_usage(p, pair, self.bar)
        else:
            size = min(320, width-12)
            x = max(6, (width-size)//2)
            paint_backplate(p, QRect(x, 3, size, self.panel_height(rows, True)-6), light=self.light)
            p.setFont(ui_font(12))
            p.setPen(QColor('#4c6178' if self.light else '#b7c9df'))
            p.drawText(x+12, 25, tr('잔량') if self.bar.options.quota_display == 'remaining' else tr('사용량'))
            for j, label in enumerate(('5h', '7d')):
                p.drawText(x+size-108+j*58, 25, label)
            for index, pair in enumerate(rows):
                y = 46+31*index
                self.rows_hit[pair.key] = p.transform().mapRect(QRect(x, y-14, size, 29))
                paint_pair(p, QRectF(x+10, y-12, 24, 24), pair, self.bar, raised=True)
                p.setPen(label_color(pair.provider, self.bar.options, light=self.light))
                p.drawText(x+42, y+5, p.fontMetrics().elidedText(pair.label, Qt.ElideRight, size-160))
                p.setPen(QColor('#16273b' if self.light else '#eef5ff'))
                for j, q in enumerate((pair.five, pair.week)):
                    p.drawText(x+size-130+j*58, y-13, 50, 26, Qt.AlignRight | Qt.AlignVCenter,
                               brief(pair, q, self.bar.options))
        p.restore()

    def draw_capsule(self, p, focus, width):
        chip = QuotaChip(self.controller, focus[0], parent=self) if focus else None
        content = chip.width() if chip else 100
        total = content + 128
        p.save()
        scale = min(1, (width-1)/total)
        p.translate(0, (54-46*scale)/2)
        p.scale(scale, scale)
        p.setBrush(self.bar.colors()[1])
        p.setPen(self.bar.colors()[2])
        p.drawRoundedRect(0, 0, total, 46, 20, 20)
        if chip:
            chip.hide()
            chip.resize(content, 40)
            p.drawPixmap(20, 3, transparent_grab(chip))
            chip.deleteLater()
        else:
            p.setPen(self.bar.colors()[0])
            p.drawText(QRect(20, 3, content, 40), Qt.AlignCenter, tr('계정 연결'))
        x = content + 30
        for symbol in ('next', 'tray', 'settings'):
            button = ToolButton(self.controller, symbol, '', self.refresh)
            button.setParent(self)
            button.hide()
            p.drawPixmap(x, 8, transparent_grab(button))
            button.deleteLater()
            x += 30
        p.restore()

    def draw_orbit(self, p, width):
        o = self.bar.options
        keys = [k for base in o.orbit_order if base in o.orbit_services
                for k in self.controller.services if k.split('.')[0]==base]
        area = QRect(0, 0, 940, 600)
        i = self.position.currentIndex()
        anchor = QRect((4, 440, 876)[i%3], (4, 270, 536)[i//3], 60, 60)
        if self.anchor_ratio:
            x, y = self.anchor_ratio
            anchor.moveTo(round(x*876), round(y*536))
        rects = placement(anchor, area, len(keys), o.orbit_layout, o.orbit_numbers)[0] if (
            self.states['orbit'].currentIndex() == 3 and keys) else []
        bounds = QRect(anchor)
        for r in rects:
            bounds = bounds.united(r)
        scale = min(1, (width-10)/bounds.width(), (self.orbit_height-10)/bounds.height())
        p.save()
        rx, ry = self.anchor_ratio or ((i % 3)/2, (i // 3)/2)
        p.translate(5+(width-10-bounds.width()*scale)*rx,
                    5+(self.orbit_height-10-bounds.height()*scale)*ry)
        p.scale(scale, scale)
        p.translate(-bounds.topLeft())
        self.dial_rect = p.transform().mapRect(anchor)
        p.drawPixmap(anchor.topLeft(), transparent_grab(self.dial))
        for key, rect in zip(keys, rects, strict=False):
            item = Item(self, self, key)
            item.hide()
            self.rows_hit[self.controller.services[key].key] = p.transform().mapRect(rect)
            item.resize(rect.size())
            p.drawPixmap(rect.topLeft(), transparent_grab(item))
            item.deleteLater()
        p.restore()

    def draw_taskbar(self, p, width, height):
        o = self.bar.options
        dock = o.taskbar_style == 'dock'
        keys = [key for key, box in self.editor.task_checks.items() if box.isChecked()]
        if self.editor.task_auto.isChecked() and not keys:
            keys = list(SERVICES)
        keys = [k for k,pair in self.task_services.items() if pair.provider in keys]
        scene = 0 if self.mode == 'all' else self.scene.currentIndex()
        strip = QRect(0, height-42, width, 42)
        tray = width-98
        p.save()
        p.setFont(ui_font(12))
        p.setPen(QColor('#1b3148' if self.light else '#ebf2fc'))
        if scene < 2:
            p.fillRect(strip, QColor('#f8fbff' if self.light else '#25324b'))
            p.drawLine(tray+8, height-19, tray+13, height-24)
            p.drawLine(tray+13, height-24, tray+18, height-19)
            if not (getattr(self.editor, 'view', '') == 'tray' or getattr(self.editor, 'view', '') == 'services' and 'tray' in o.active_modes):
                p.drawEllipse(QPoint(tray+32, height-21), 4, 4)
            p.drawText(tray+46, height-17, '10:24')
            for x in range(16, tray-26 if scene == 1 and dock else 94, 34):
                p.setPen(Qt.NoPen)
                if x == 16:
                    p.setBrush(QColor('#087dc5' if self.light else '#5cc2fa'))
                    for dx in (0, 10):
                        for dy in (0, 10):
                            p.drawRect(x+dx, height-31+dy, 9, 9)
                elif x == 50:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor('#ab6918' if self.light else '#efc766'), 1.5))
                    p.drawRoundedRect(x, height-27, 18, 13, 3, 3)
                    p.drawLine(x+2, height-30, x+8, height-30)
                elif x == 84:
                    p.setPen(QPen(QColor('#007c6f' if self.light else '#65dcc8'), 1.4))
                    p.drawEllipse(x, height-30, 18, 18)
                    p.drawEllipse(x+6, height-30, 6, 18)
                    p.drawLine(x, height-21, x+18, height-21)
                else:
                    p.setBrush(QColor('#536984' if self.light else '#8493b0'))
                    p.drawRoundedRect(x, height-31, 20, 20, 4, 4)
        shell = Shell(strip, tray, tray if scene == 1 else 104, scene == 2, scene == 3)
        target = layout(QRect(0, 0, width, height), shell, len(keys), o) if dock else (
            QRect(116, height-35, 28, 28) if scene < 2 and keys else None)
        if target:
            size = target.height()
            raised = dock and not strip.intersects(target)
            if raised:
                paint_backplate(p, target.adjusted(-4, -3, 4, 3), light=self.light)
            for i, key in enumerate(keys):
                x = target.x()+i*(size+(o.dock_gap if dock else 12))
                self.hits[key] = QRectF(x, target.y(), size, size)
                paint_pair(p, self.hits[key], self.task_services[key], self.bar, raised=raised)
                if not dock:
                    p.fillRect(x+9, height-5, 10, 3, QColor('#245cce' if self.light else '#84b6ff'))
        else:
            p.setPen(QColor('#465774' if self.light else '#b2bfd6'))
            p.drawText(QPoint(12, height-56), self.scene.currentText() if keys else tr('선택 없음'))
        if self.peek in self.hits and target.top() < 118:
            pair = self.task_services[self.peek]
            p.setPen(label_color(pair.provider, o, light=self.light))
            single_line = target.top() < 68
            p.drawText(12, 15 if single_line else 23, pair.label)
            p.setPen(QColor('#16273b' if self.light else '#f4f8ff'))
            for j, (label, quota) in enumerate((('5h', pair.five), ('7d', pair.week))):
                countdown = reset_countdown(quota) if quota else '—'
                x, y = (106+j*178, 15) if single_line else (12, 42+j*18)
                p.drawText(x, y, f'{label}   {brief(pair, quota, o)}    {countdown}')
        elif self.peek in self.hits:
            pair = self.task_services[self.peek]
            tip_width = usage_width(pair)
            x = max(6, min(width-tip_width-8, int(self.hits[self.peek].center().x())-tip_width//2))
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
