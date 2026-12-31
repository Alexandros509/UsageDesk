"""Read-only quota history dashboard with explicit archive deletion."""
import sqlite3
from datetime import datetime

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from .history import cycle
from .profiles import SERVICES
from .profiles import local as L


def pace(rows, minutes):
    if len(rows)<2:
        return None
    end = rows[-1][0]
    start = end-minutes*60
    a = min(rows,key=lambda r:abs(r[0]-start))
    if abs(a[0]-start)>minutes*18 or a[0]>=end:
        return None
    return (rows[-1][1]-a[1])*3600/(end-a[0])


def projection(rows, rate):
    t,u,r = rows[-1]
    if not r or r<=t:
        return None,None,None
    left = max(0,100-u)
    hours = (r-t)/3600
    return (left/hours, None if rate is None else max(0,left-rate*hours),
            t+left*3600/rate if rate and rate*hours>=left else None)


def clock(stamp):
    return datetime.fromtimestamp(stamp).strftime('%m/%d %H:%M') if stamp else '—'


def fmt(value):
    return '—' if value is None else f'{value:.2f}%'


class Analysis(QDialog):
    def __init__(self,pane):
        super().__init__(pane)
        self.book = pane.profiles
        self.h = self.book.history
        self.setWindowTitle(L('사용량 분석','Usage analytics'))
        self.resize(860,550)
        self.layout_box = layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.select = QComboBox()
        row.addWidget(self.select,1)
        self.archive = QCheckBox(L('보존 기록 포함','Include archives'))
        row.addWidget(self.archive)
        self.remove = QPushButton(L('보존 기록 삭제','Delete archive'))
        row.addWidget(self.remove)
        self.remove.clicked.connect(self.delete)
        self.archive.toggled.connect(self.reload)
        self.select.currentIndexChanged.connect(self.render)
        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setStyleSheet('font-size:17px;font-weight:600;padding:14px;border:1px solid #76849e;border-radius:10px')
        layout.addWidget(self.stats)
        self.table = QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels([L('전체 계정 · 한도','All accounts · limit'),L('잔량','Left'),
                                    L('초기화','Reset'),L('시간당 권장','Budget/h'),L('예상 소진','Depletion')])
        self.table.setColumnWidth(0,300)
        for j in range(1,4):
            self.table.setColumnWidth(j,120)
        layout.addWidget(self.table)
        self.table.itemClicked.connect(lambda item,_:self.select.setCurrentIndex(self.table.indexOfTopLevelItem(item)))
        self.reload()

    def reload(self):
        self.select.blockSignals(True)
        self.select.clear()
        self.table.clear()
        try:
            for key in self.h.keys(self.archive.isChecked()):
                uid,service,pool,quota,window,archive = key
                account = next((a for a in self.book.rows if a.uid==uid),None)
                name = account.name if account else L('보존 ','Archive ')+uid[:6]
                label = SERVICES.get(service,service)+' · '+name+' · '+pool+' / '+quota
                rows = self.h.read(key)
                if not rows:
                    continue
                self.select.addItem(label,key)
                t,u,r = rows[-1]
                budget,_,eta = projection(rows,pace(rows,60))
                item = QTreeWidgetItem(self.table,[label,fmt(max(0,100-u)),clock(r),fmt(budget),clock(eta)])
                item.setToolTip(0,label)
        except sqlite3.Error:
            self.book.history_error = True
        self.select.blockSignals(False)
        self.render()

    def delete(self):
        key = self.select.currentData()
        if key and key[-1] and QMessageBox.question(self,'UsageDesk',L('이 계정의 모든 보존 기록을 영구 삭제할까요?',
                'Permanently delete all archived limits for this account?'))==QMessageBox.Yes:
            try:
                self.h.detach(key[0],True)
                self.reload()
            except sqlite3.Error:
                QMessageBox.warning(self,'UsageDesk',L('삭제 실패','Delete failed'))

    def render(self):
        key = self.select.currentData()
        self.remove.setEnabled(bool(key and key[-1]))
        if self.book.history_error or not key:
            self.stats.setText(L('기록 저장소 오류','History unavailable') if self.book.history_error else
                               L('사용률을 처음 조회하면 기록이 시작됩니다.','History starts with the first percentage reading.'))
            return
        try:
            rows = self.h.read(key)
        except sqlite3.Error:
            self.stats.setText(L('기록 조회 실패','Read failed'))
            return
        if not rows:
            return
        current = cycle(rows)
        t,u,r = current[-1]
        rate = pace(current,60)
        budget,expected,eta = projection(current,rate)
        self.stats.setText(L(f'{clock(t)} 기준   ·   잔량 {fmt(max(0,100-u))}   ·   초기화 {clock(r)}   ·   시간당 권장 {fmt(budget)}\n'
                             f'시간당 소모 {fmt(rate)}   ·   초기화 직전 예상 잔량 {fmt(expected)}   ·   예상 소진 {clock(eta)}',
                             f'As of {clock(t)}   ·   Left {fmt(max(0,100-u))}   ·   Reset {clock(r)}   ·   Budget/h {fmt(budget)}\n'
                             f'Pace/h {fmt(rate)}   ·   Forecast left {fmt(expected)}   ·   Depletion {clock(eta)}'))
