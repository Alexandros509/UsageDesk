"""Native controls for the display settings studio."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .appearance import dark_windows, theme_tokens
from .i18n import tr
from .quota_view import SERVICES


def nav_icon(key):
    image = QPixmap(36, 36)
    image.fill(Qt.transparent)
    with QPainter(image) as p:
        p.scale(2, 2)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor('#96a8bf' if dark_windows() else '#52677f'), 1.4, Qt.SolidLine, Qt.RoundCap))
        if key in ('orbit', 'colors', 'tray', 'general'):
            p.drawEllipse(QPointF(9, 9), 6, 6)
            p.drawEllipse(QPointF(9, 9), 2, 2)
            if key == 'colors':
                p.drawPoint(9, 5)
                p.drawPoint(5, 9)
        elif key in ('services', 'programs'):
            for x in (2, 10):
                for y in (2, 10):
                    p.drawRoundedRect(QRectF(x, y, 6, 6), 1, 1)
        elif key in ('usage', 'graph', 'diagnostics'):
            p.drawPolyline([QPointF(2, 13), QPointF(6, 7), QPointF(10, 11), QPointF(16, 4)])
            p.drawLine(2, 16, 16, 16)
        elif key == 'capsule':
            p.rotate(-30)
            p.drawRoundedRect(QRectF(-4, 8, 15, 8), 4, 4)
        else:
            p.drawRoundedRect(QRectF(2, 3, 14, 12), 2, 2)
            if key == 'taskbar':
                p.drawLine(2, 11, 16, 11)
                p.drawLine(7, 11, 7, 15)
            elif key == 'mini':
                p.drawLine(6, 3, 6, 15)
                p.drawLine(12, 3, 12, 15)
            else:
                p.drawLine(2, 7, 16, 7)
    return QIcon(image)


class Switch(QCheckBox):
    def sizeHint(self):
        return QSize(38, 24)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setOpacity(1 if self.isEnabled() else .46)
            p.setPen(QPen(QColor('#22baa4'), 1) if self.hasFocus() else Qt.NoPen)
            p.setBrush(QColor('#59ddc6' if self.isChecked() else '#9aa9be'))
            p.drawRoundedRect(QRectF(2, 2, 34, 20), 10, 10)
            p.setBrush(QColor('#172032' if self.isChecked() else '#ffffff'))
            p.drawEllipse(QPointF(26 if self.isChecked() else 12, 12), 7, 7)


class StyleCard(QPushButton):
    def __init__(self, name, note, dock):
        super().__init__()
        self.name, self.note, self.dock = name, note, dock
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet('min-height:92px;max-height:92px;padding:0;border:0')
        self.setFixedHeight(92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event):
        t = theme_tokens(dark_windows())
        accent = '#65e5cc' if dark_windows() else '#007568'
        selected = self.isChecked()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(('#163631' if dark_windows() else '#e0f8f1') if selected else t['surface']))
            p.setPen(QPen(QColor(accent if selected or self.hasFocus() else t['border_strong']), 1))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 9, 9)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#131d2f'))
            p.drawRoundedRect(10, 10, self.width()-20, 25, 5, 5)
            for x in (18, 32, 46):
                p.setBrush(QColor('#7789a6'))
                p.drawRoundedRect(x, 18, 10, 10, 2, 2)
            p.setBrush(Qt.NoBrush)
            for i, color in enumerate(('#ff9266', '#59dfcd', '#8abdff')):
                p.setPen(QPen(QColor(color), 2))
                p.drawEllipse(QPointF((self.width()-86 if self.dock else 68)+i*15, 23), 5, 5)
            p.setPen(QColor('#c1cede'))
            p.drawLine(self.width()-35, 19, self.width()-35, 27)
            p.drawEllipse(QPointF(self.width()-24, 23), 4, 4)
            p.setPen(QColor(accent if selected else t['text']))
            f = p.font()
            f.setBold(True)
            p.setFont(f)
            p.drawText(12, 56, self.name)
            if selected:
                p.drawLine(self.width()-26, 50, self.width()-22, 54)
                p.drawLine(self.width()-22, 54, self.width()-16, 46)
            f.setBold(False)
            f.setPixelSize(12)
            p.setFont(f)
            p.setPen(QColor(t['muted']))
            p.drawText(12, 77, p.fontMetrics().elidedText(self.note, Qt.ElideRight, self.width()-20))


def card(title):
    box = QFrame()
    box.setObjectName('studioCard')
    col = QVBoxLayout(box)
    col.setContentsMargins(14, 12, 14, 14)
    col.setSpacing(10)
    caption = QLabel(title)
    caption.setObjectName('cardCaption')
    col.addWidget(caption)
    return box, col


def linked_switch(layout, text, source, icon=None):
    row = QHBoxLayout()
    if icon:
        logo = QLabel()
        logo.setPixmap(icon.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row.addWidget(logo)
    label = QLabel(text)
    label.setWordWrap(True)
    row.addWidget(label, 1)
    toggle = Switch()
    toggle.setProperty("mirror", True)
    toggle.setFixedSize(38, 24)
    toggle.setAccessibleName(text)
    toggle.setChecked(source.isChecked())
    toggle.setEnabled(source.isEnabled())
    source.toggled.connect(toggle.setChecked)
    toggle.toggled.connect(source.setChecked)
    toggle.setCursor(Qt.PointingHandCursor)
    row.addWidget(toggle)
    layout.addLayout(row)
    return toggle


def linked_combo(layout, title, source):
    copy = QComboBox()
    copy.setProperty("mirror", True)
    copy.setAccessibleName(title)
    copy.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    copy.setMinimumContentsLength(6)
    for i in range(source.count()):
        copy.addItem(source.itemText(i), source.itemData(i))
    copy.setCurrentIndex(source.currentIndex())
    copy.currentIndexChanged.connect(source.setCurrentIndex)
    source.currentIndexChanged.connect(copy.setCurrentIndex)
    layout.addRow(title, copy)
    return copy


def task_cards(editor, parent, task_layout, task_group, hint):
    box, col = card(tr('작업 표시줄 사용'))
    heading = col.takeAt(0).widget()
    heading.deleteLater()
    editor.enable_strip = linked_switch(col, tr('작업 표시줄 사용'), editor.task_switch)
    editor.enable_strip.setEnabled(True)
    def disable_only(checked):
        if not checked and editor.surface_mode.currentData() == 'taskbar':
            editor.surface_mode.setCurrentIndex(editor.surface_mode.findData('tray'))
    editor.enable_strip.toggled.connect(disable_only)
    row = QHBoxLayout()
    editor.styles = []
    for i, (name, note) in enumerate(((tr('Windows 기본 버튼'), tr('앱 사이에서 드래그 정렬')),
                                      (tr('트레이 왼쪽 밀착'), tr('시계 영역 옆에 모아서 표시')))):
        button = StyleCard(name, note, bool(i))
        button.setChecked(editor.taskbar_style.currentIndex() == i)
        button.clicked.connect(lambda _, index=i: editor.taskbar_style.setCurrentIndex(index))
        button.clicked.connect(lambda: sync())
        row.addWidget(button, 1)
        editor.styles.append(button)
    col.addLayout(row)
    box.setMinimumHeight(156)
    task_layout.removeWidget(task_group)
    task_layout.insertWidget(0, box)
    editor.style_row, editor.style_box = row, box
    columns = editor.task_columns = QHBoxLayout()
    columns.setSpacing(12)
    task_layout.insertLayout(1, columns)
    services, left = card(tr('표시할 서비스'))
    linked_switch(left, tr('연결된 서비스 자동 선택'), editor.task_auto)
    editor.task_toggles = {}
    for key, name in SERVICES.items():
        vendor = {'claude': 'Anthropic', 'codex': 'ChatGPT', 'antigravity': 'Antigravity',
                  'grokbot': 'Cursor · 7d'}[key]
        toggle = linked_switch(left, name+'\n'+vendor, editor.task_checks[key],
                               parent.bar.service_images['grok' if key == 'grokbot' else key])
        editor.task_toggles[key] = toggle
        editor.task_auto.toggled.connect(toggle.setDisabled)
    columns.addWidget(services, 0, Qt.AlignTop)
    right = QVBoxLayout()
    columns.addLayout(right, 0)
    right.addWidget(task_group)
    task_group.setTitle(tr('밀착 위치와 간격'))
    form = task_group.layout()
    form.setRowVisible(editor.taskbar_style, False)
    form.setRowVisible(editor.task_switch, False)
    form.setRowVisible(hint, False)
    other, fields = card(tr('기본 표시 방식'))
    shared = QFormLayout()
    shared.setRowWrapPolicy(QFormLayout.WrapLongRows)
    fields.addLayout(shared)
    linked_combo(shared, tr('표시 방식'), editor.surface_mode)
    linked_combo(shared, tr('비율 기준'), editor.quota_display)
    right.addWidget(other)
    right.addStretch()
    def sync():
        for i, button in enumerate(editor.styles):
            button.setChecked(editor.taskbar_style.currentIndex() == i)
        task_group.setVisible(editor.taskbar_style.currentData() == 'dock')
        only = editor.surface_mode.currentData() == 'taskbar'
        editor.enable_strip.blockSignals(True)
        editor.enable_strip.setChecked(only or editor.taskbar_enabled.isChecked())
        editor.enable_strip.blockSignals(False)
    editor.taskbar_style.currentIndexChanged.connect(sync)
    editor.surface_mode.currentIndexChanged.connect(sync)
    editor.taskbar_enabled.toggled.connect(sync)
    sync()
