"""Settings overview widgets. Reuse the account pane's live data and existing actions."""
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .formatting import reset_countdown
from .i18n import tr
from .pace import PaceGraphWidget, build_pace_points
from .quota_view import SERVICES, service_pairs, value


class QuotaCell(QWidget):
    def __init__(self, color):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(4)
        self.caption = QLabel()
        self.caption.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(
            'QProgressBar{border:0;background:rgba(124,142,166,45);border-radius:3px;}'
            'QProgressBar::chunk{border-radius:3px;background:'+color+';}')
        layout.addWidget(self.caption)
        layout.addWidget(self.bar)

    def display(self, pair, quota, options):
        amount = value(pair, quota, options) if quota else None
        text = '—' if amount is None else f'{amount:g}%'
        countdown = reset_countdown(quota) if quota and quota.reset_at_utc else ''
        self.caption.setText(text + ('   ' + countdown if countdown else ''))
        self.setToolTip(self.caption.text())
        self.bar.setValue(round(10 * amount) if amount is not None else 0)


class AccountOverview(QGroupBox):
    def __init__(self, pane):
        super().__init__()
        self.pane = pane
        self.selected = 'claude'
        self.buttons = {}
        self.cards = {}
        self.cells = {}
        self.statuses = {}
        self.connect_buttons = {}
        self.links = {}
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(12, 8, 12, 10)
        self.grid.setHorizontalSpacing(15)
        self.grid.setVerticalSpacing(6)
        self.periods = [QLabel(), QLabel()]
        self.grid.addWidget(QLabel(tr('서비스')), 0, 0)
        for n, label in enumerate(self.periods, 1):
            self.grid.addWidget(label, 0, n)
            self.grid.setColumnStretch(n, 1)
        self.grid.addWidget(QLabel(tr('연결 상태')), 0, 3)
        self.grid.addWidget(QLabel(tr('서비스 배치')), 0, 4)
        self.detail = QPushButton(tr('상세 접기'))
        self.detail.setCheckable(True)
        self.detail.setChecked(True)
        self.detail.toggled.connect(self.expand)
        self.graph = PaceGraphWidget([], now=datetime.now(UTC))
        self.graph.setMaximumHeight(220)
        for row, (key, name) in enumerate(SERVICES.items(), 1):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setProperty('scenario', True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, k=key: self.select_service(k))
            self.buttons[key] = button
            asset = {'codex': 'openai'}.get(key, key)
            button.setIcon(QIcon(str(Path(__file__).parent / 'assets' / (asset+'.svg'))))
            button.setIconSize(QSize(21, 21))
            self.grid.addWidget(button, row, 0)
            self.cells[key] = (QuotaCell('#19b28b'), QuotaCell('#9a7aeb'))
            for col, cell in enumerate(self.cells[key], 1):
                self.grid.addWidget(cell, row, col)
                cell.setCursor(Qt.PointingHandCursor)
                cell.mousePressEvent = lambda event, k=key: self.choose(k)
            self.statuses[key] = QLabel()
            self.grid.addWidget(self.statuses[key], row, 3)
            connect = QPushButton(tr('연결하기'))
            connect.setCursor(Qt.PointingHandCursor)
            connect.clicked.connect(lambda _, k=key: self.connect_service(k))
            self.connect_buttons[key] = connect
            self.grid.addWidget(connect, row, 3)
            link = QPushButton()
            link.clicked.connect(lambda: self.window().navigate(12))
            self.links[key] = link
            self.grid.addWidget(link, row, 4)
        self.grid.addWidget(self.detail, len(SERVICES) + 1, 3, 1, 2)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_links()

    def refresh_links(self):
        owner = self.window()
        if not hasattr(owner, 'bar') or not hasattr(owner.bar, 'compact'):
            return
        for key, _, _, _, badges in display_rows(owner):
            if key not in self.links:
                continue
            link = self.links[key]
            link.setText(str(sum(page != 12 for _, page in badges)) + ' / 5  ›')
            link.setToolTip(' · '.join(label for label, _ in badges))

    def select_service(self, key):
        if (not self.connect_buttons[key].isHidden() and self.connect_buttons[key].isEnabled()
                and self.pane.sessions[key].tokens is None):
            self.connect_service(key)
        else:
            self.choose(key)

    def connect_service(self, key):
        self.choose(key)
        self.pane.login(key)

    def choose(self, key):
        self.selected = key
        self.detail.setChecked(True)
        self.refresh()

    def expand(self, expanded):
        self.detail.setText(tr('상세 접기') if expanded else tr('상세 펼치기'))
        self.refresh()

    def refresh(self):
        pane = self.pane
        options = SimpleNamespace(quota_display=pane._quota_display_mode())
        unit = tr('잔량') if options.quota_display == 'remaining' else tr('사용량')
        for label, period in zip(self.periods, ('5h', '7d'), strict=True):
            label.setText(period + ' · ' + unit)
        for key, pair in service_pairs(pane.snapshots, pane.errors, {}).items():
            for cell, q in zip(self.cells[key], (pair.five, pair.week), strict=True):
                cell.display(pair, q, options)
            status, tone = connection_status(pane, key)
            self.statuses[key].setText(tr('확인 중…') if key in pane.tasks else status)
            offer = tone != 'connected' and key not in pane.tasks
            self.statuses[key].setVisible(not offer)
            action = self.connect_buttons[key]
            action.setVisible(offer)
            text = tr('연결하기') if tone == 'inactive' else tr('다시 연결')
            action.setText(text)
            action.setAccessibleName(f'{SERVICES[key]} · {text}')
            action.setEnabled(pane.cards[key][2][0].isEnabled())
            action.setToolTip(pane.cards[key][0].text())
        for key, card in self.cards.items():
            active = self.selected == key
            self.buttons[key].setChecked(active)
            card.setVisible(active and self.detail.isChecked())
        snapshot = pane.snapshots.get(self.selected)
        self.graph.points = build_pace_points(self.selected, snapshot) if snapshot else []
        self.graph.now = datetime.now(UTC)
        self.graph.weekdays_only = pane.prefs.pace_weekdays_only
        self.graph.setVisible(bool(self.graph.points) and self.detail.isChecked()
                              and pane.prefs.graph_style != 'pace')
        self.graph.update()
        self.refresh_links()


def connection_status(pane, key):
    if pane.errors.get(key):
        return tr('조회 실패'), 'warning'
    if pane.sessions[key].tokens is not None or key in pane.snapshots:
        return tr('연결됨'), 'connected'
    return tr('미연결'), 'inactive'


def display_rows(owner):
    from .display_options import visible_limits

    pane, bar = owner.usage, owner.bar
    o, compact = bar.options, bar.compact
    focus = compact.focused_pair() if compact.pairs else None
    for key, name in SERVICES.items():
        status, tone = connection_status(pane, key)
        badges = []
        snap = pane.snapshots.get(key)
        if 'classic' in o.active_modes and visible_limits(snap, key, o, 'classic'):
            badges.append((tr('전체 바'), 4))
        if 'capsule' in o.active_modes and focus and focus.provider == key:
            badges.append((tr('집중 캡슐'), 8))
        if 'tray' in o.active_modes and any(p.provider == key for p in compact.tray_pairs):
            badges.append((tr('트레이 한 칸'), 9))
        if 'orbit' in o.active_modes and key in o.orbit_services:
            badges.append((tr('플로팅 버튼'), 10))
        if 'taskbar' in o.active_modes and (key in o.taskbar_services or (
                'auto' in o.taskbar_services and (snap or pane.sessions[key].tokens is not None))):
            badges.append((tr('작업 표시줄'), 11))
        yield key, name, status, tone, tuple(badges or [(tr('숨김'), 12)])
