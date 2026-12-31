"""Read-only quota history dashboard with explicit archive deletion."""

import sqlite3
from datetime import datetime

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .history import cycle, pace, personal, projection
from .profiles import SERVICES
from .profiles import local as L


def clock(stamp):
    return datetime.fromtimestamp(stamp).strftime("%m/%d %H:%M") if stamp else "—"


def fmt(value):
    return "—" if value is None else f"{value:.2f}%"


class Plot(QWidget):
    rows = ()
    rate = None

    def paintEvent(self, event):
        if not self.rows:
            return
        t, u, r = self.rows[-1]
        first = self.rows[0][0]
        end = max(t, r or t) if self.rate is not None else t
        w, h = self.width() - 104, self.height() - 46

        def point(stamp, used):
            return QPointF(
                50 + w * (stamp - first) / max(1, end - first), 18 + h * min(100, used) / 100
            )

        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            for y in (0, 50, 100):
                p.setPen(self.palette().text().color())
                p.drawText(4, int(point(t, y).y()) + 5, str(100 - y) + "%")
                p.setPen(QColor(128, 140, 155, 75))
                p.drawLine(point(first, y), point(end, y))
            p.setPen(self.palette().text().color())
            p.drawText(50, h + 40, clock(first))
            p.drawText(w - 42, h + 40, clock(end))
            p.setPen(QPen(QColor("#24b39e"), 2))
            for a, b in zip(self.rows, self.rows[1:], strict=False):
                if a[2] == b[2] and a[1] <= b[1]:
                    p.drawLine(point(*a[:2]), point(*b[:2]))
            p.drawEllipse(point(t, u), 3, 3)
            if end > t:
                p.setPen(QPen(QColor("#8c82ee"), 2, Qt.DashLine))
                stop = projection(self.rows, self.rate)[2] or end
                p.drawLine(point(t, u), point(stop, u + self.rate * (stop - t) / 3600))
                if stop < end:
                    p.drawLine(point(stop, 100), point(end, 100))


class Analysis(QDialog):
    def __init__(self, pane):
        super().__init__(pane)
        self.book = pane.profiles
        self.h = self.book.history
        self.setWindowTitle(L("사용량 분석", "Usage analytics"))
        self.resize(860, 550)
        self.layout_box = layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.service = QComboBox()
        self.service.addItem(L("전체 서비스", "All services"), "")
        for provider, title in SERVICES.items():
            self.service.addItem(title, provider)
        row.addWidget(self.service)
        self.service.currentIndexChanged.connect(self.reload)
        self.select = QComboBox()
        row.addWidget(self.select, 1)
        self.archive = QCheckBox(L("보존 기록 포함", "Include archives"))
        row.addWidget(self.archive)
        self.remove = QPushButton(L("보존 기록 삭제", "Delete archive"))
        row.addWidget(self.remove)
        self.remove.clicked.connect(self.delete)
        self.archive.toggled.connect(self.reload)
        self.select.currentIndexChanged.connect(self.render)
        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setStyleSheet(
            "font-size:17px;font-weight:600;padding:14px;border:1px solid #76849e;border-radius:10px"
        )
        layout.addWidget(self.stats)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.period = QComboBox()
        self.period.addItems(
            [L("현재 주기", "Current cycle"), L("최근 7일", "7 days"), L("최근 30일", "30 days")]
        )
        controls.addWidget(self.period)
        self.interval = QComboBox()
        self.minutes = (10, 30, 60, 120, 180)
        self.interval.addItems([str(m) + L("분 기준", " min") for m in self.minutes])
        self.interval.setCurrentIndex(2)
        controls.addWidget(self.interval)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(5, 20)
        self.slider.setValue(10)
        controls.addWidget(self.slider)
        self.factor = QLabel()
        controls.addWidget(self.factor)
        self.plot = Plot()
        self.plot.setMinimumHeight(155)
        layout.addWidget(self.plot)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.compare = QTreeWidget()
        self.compare.setRootIsDecorated(False)
        self.compare.setHeaderLabels(
            [
                L("기준", "Window"),
                L("소모량(환산)", "Est. use"),
                L("시간당", "Hourly"),
                L("예상 잔량", "Forecast left"),
                L("예상 소진", "Depletion"),
            ]
        )
        for i in range(4):
            self.compare.setColumnWidth(i, 145)
        self.compare.setFixedHeight(156)
        self.compare.itemClicked.connect(
            lambda item, _: self.interval.setCurrentIndex(self.compare.indexOfTopLevelItem(item))
        )
        layout.addWidget(self.compare)
        self.slider.valueChanged.connect(self.render)
        self.period.currentIndexChanged.connect(self.render)
        self.interval.currentIndexChanged.connect(self.render)
        self.table = QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels(
            [
                L("전체 계정 · 한도", "All accounts · limit"),
                L("잔량", "Left"),
                L("초기화", "Reset"),
                L("시간당 권장", "Budget/h"),
                L("예상 소진", "Depletion"),
            ]
        )
        self.table.setColumnWidth(0, 300)
        for j in range(1, 4):
            self.table.setColumnWidth(j, 120)
        layout.addWidget(self.table)
        self.table.itemClicked.connect(
            lambda item, _: self.select.setCurrentIndex(self.table.indexOfTopLevelItem(item))
        )
        self.advice = QLabel()
        self.advice.setTextFormat(Qt.PlainText)
        self.advice.setWordWrap(True)
        layout.addWidget(self.advice)
        self.learned = QLabel()
        self.learned.setWordWrap(True)
        layout.addWidget(self.learned)
        self.alert = QCheckBox(
            L(
                "초기화 전 소진 예상 시 알림 · 최근 1시간 기준",
                "Warn about depletion before reset · past hour",
            )
        )
        self.alert.setChecked(self.book.settings.get("warn", False))
        self.alert.toggled.connect(self.set_warning)
        layout.addWidget(self.alert)
        self.reload()

    def set_warning(self, enabled):
        from .ports import ProviderError

        try:
            self.book.save(self.book.rows, dict(self.book.settings, warn=enabled))
        except (ProviderError, OSError, ValueError):
            self.alert.blockSignals(True)
            self.alert.setChecked(not enabled)
            self.alert.blockSignals(False)
            QMessageBox.warning(self, "UsageDesk", L("저장 실패", "Save failed"))

    def reload(self):
        self.select.blockSignals(True)
        self.select.clear()
        self.table.clear()
        try:
            for key in self.h.keys(self.archive.isChecked()):
                uid, service, pool, quota, window, archive = key
                if self.service.currentData() and service != self.service.currentData():
                    continue
                account = next((a for a in self.book.rows if a.uid == uid), None)
                name = account.name if account else L("보존 ", "Archive ") + uid[:6]
                period = {18000: "5h", 604800: "7d"}.get(window, "")
                limit = {"five_hour": "5h", "seven_day": "7d"}.get(quota, quota.replace("_", " "))
                limit = (period + " · " if period and period != limit else "") + limit
                label = (
                    SERVICES.get(service, service)
                    + " · "
                    + name
                    + " · "
                    + ("" if pool == "account" else pool + " / ")
                    + limit
                )
                if service == "antigravity":
                    snapshot = self.book.snapshot(account) if account else None
                    friendly = (
                        next((q.label for q in snapshot.limits if q.key == quota), None)
                        if snapshot
                        else None
                    )
                    label = (
                        "Gemini · "
                        + name
                        + " · "
                        + (friendly or L("그룹 ", "Group ") + pool[:4] + " · " + period)
                    )
                rows = self.h.read(key)
                if not rows:
                    continue
                self.select.addItem(label, key)
                t, u, r = rows[-1]
                budget, _, eta = projection(rows, pace(rows, 60))
                item = QTreeWidgetItem(
                    self.table, [label, fmt(max(0, 100 - u)), clock(r), fmt(budget), clock(eta)]
                )
                if eta and not archive:
                    item.setForeground(4, QColor("#ec8046"))
                item.setToolTip(0, label)
        except sqlite3.Error:
            self.book.history_error = True
        self.select.blockSignals(False)
        self.render()

    def delete(self):
        key = self.select.currentData()
        if (
            key
            and key[-1]
            and QMessageBox.question(
                self,
                "UsageDesk",
                L(
                    "이 계정의 모든 보존 기록을 영구 삭제할까요?",
                    "Permanently delete all archived limits for this account?",
                ),
            )
            == QMessageBox.Yes
        ):
            try:
                self.h.detach(key[0], True)
                self.reload()
            except sqlite3.Error:
                QMessageBox.warning(self, "UsageDesk", L("삭제 실패", "Delete failed"))

    def render(self):
        key = self.select.currentData()
        self.plot.rows = ()
        self.plot.update()
        self.summary.clear()
        self.learned.clear()
        self.advice.clear()
        if self.select.currentIndex() >= 0:
            self.table.setCurrentItem(self.table.topLevelItem(self.select.currentIndex()))
        self.compare.clear()
        factor = self.slider.value() / 10
        self.factor.setText(L("소비 강도", "Pace") + f"  {factor:.1f}×")
        self.remove.setEnabled(bool(key and key[-1]))
        if self.book.history_error or not key:
            self.stats.setText(
                L("기록 저장소 오류", "History unavailable")
                if self.book.history_error
                else L(
                    "사용률을 처음 조회하면 기록이 시작됩니다.",
                    "History starts with the first percentage reading.",
                )
            )
            return
        try:
            rows = self.h.read(key, (0, 7, 30)[self.period.currentIndex()])
        except sqlite3.Error:
            self.stats.setText(L("기록 조회 실패", "Read failed"))
            return
        if not rows:
            self.stats.setText(L("기간 내 기록 없음", "No readings in range"))
            return
        balances = self.book.balances(key[1])
        if key[0] in balances:
            msg = L(
                "현재 실효 잔량 · 제공된 5h/7d 중 최소 ", "Current balance · lower available 5h/7d "
            ) + fmt(balances[key[0]])
            suggestion = self.book.suggested(key[0], key[1])
            if suggestion:
                name, value = suggestion
                msg += (
                    L("     여유 계정 추천   ", "     More available   ")
                    + name
                    + " · "
                    + fmt(value)
                )
            self.advice.setText(msg)
        pred, error, n = personal(rows)
        err = f"{error:.2f} %p" if error is not None else "—"
        self.learned.setText(
            L(
                f"같은 시간대의 시간당 소모 예측 {fmt(pred)}    평균 절대 오차 {err} · {n}회 검증    (시간대별 3개 표본부터)",
                f"Personal hourly estimate {fmt(pred)}    MAE {err} · {n} checks    (3 samples per hour required)",
            )
        )
        current = cycle(rows)
        t, u, r = current[-1]
        rate = pace(current, self.minutes[self.interval.currentIndex()])
        if rate is not None:
            rate *= factor
        self.plot.rows, self.plot.rate = rows, rate
        for j, m in enumerate(self.minutes):
            speed = pace(current, m)
            _, left, stop = projection(current, speed)
            item = QTreeWidgetItem(
                self.compare,
                [
                    str(m) + L("분", " min"),
                    fmt(speed * m / 60 if speed is not None else None),
                    fmt(speed),
                    fmt(left),
                    clock(stop),
                ],
            )
            item.setSelected(j == self.interval.currentIndex())
        deltas = [
            (datetime.fromtimestamp(b[0]), b[1] - a[1])
            for a, b in zip(rows, rows[1:], strict=False)
            if a[2] == b[2] and b[1] > a[1]
        ]
        totals = {}
        weekdays = {}
        for stamp, delta in deltas:
            hour = stamp.hour
            weekdays[stamp.weekday()] = weekdays.get(stamp.weekday(), 0) + delta
            totals[hour] = totals.get(hour, 0) + delta
        peak = str(max(totals, key=totals.get)) + ":00" if totals else "—"
        if weekdays:
            day = max(weekdays, key=weekdays.get)
            peak = (
                L(
                    "월화수목금토일"[day] + "요일",
                    ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day],
                )
                + " / "
                + peak
            )
        days = (t - rows[0][0]) / 86400
        daily = fmt(sum(totals.values()) / days if days >= 1 else None)
        count = sum(
            a[1] < 100 <= b[1] and a[2] == b[2] for a, b in zip(rows, rows[1:], strict=False)
        )
        self.summary.setText(
            L(
                f"실선 실측 · 점선 예측    일평균 {daily}    증가 관측 피크 {peak}    소진 {count}회    — 자료 부족 또는 소진 없음",
                f"Solid actual · dashed forecast    Daily {daily}    Peak {peak}    Exhausted {count}    — insufficient data or no depletion",
            )
        )
        budget, expected, eta = projection(current, rate)
        self.stats.setText(
            L(
                f"{clock(t)} 기준   ·   잔량 {fmt(max(0, 100 - u))}   ·   초기화 {clock(r)}   ·   시간당 권장 {fmt(budget)}\n"
                f"시간당 소모 {fmt(rate)}   ·   초기화 직전 예상 잔량 {fmt(expected)}   ·   예상 소진 {clock(eta)}",
                f"As of {clock(t)}   ·   Left {fmt(max(0, 100 - u))}   ·   Reset {clock(r)}   ·   Budget/h {fmt(budget)}\n"
                f"Pace/h {fmt(rate)}   ·   Forecast left {fmt(expected)}   ·   Depletion {clock(eta)}",
            )
        )
