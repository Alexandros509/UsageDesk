"""Qt rendering for one provider. Rebuild rows only when the displayed data changes."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout

from .formatting import format_clock_time, limit_color_hex
from .i18n import tr
from .pace import PaceGraphWidget, build_pace_points
from .quota_rules import effective_usage


def label(text=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


class ClickableLabel(QLabel):
    clicked = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def reset_text(reset, now, time_format):
    seconds = (reset - now).total_seconds()
    remaining = (
        tr("초기화 확인 대기") if seconds <= 0 else
        tr("{p0}시간 {p1}분 남음", p0=int(seconds)//3600, p1=int(seconds)%3600//60)
    )
    return tr("초기화 {p0} · {p1}", p0=format_clock_time(reset, time_format), p1=remaining)


class UsageRows(QVBoxLayout):
    def __init__(self, parent, key, on_toggle):
        super().__init__(parent)
        self.key = key
        self.on_toggle = on_toggle
        self.signature = None
        self.graph = None
        self.resets = []

    def sync(self, snapshot, now, show_remaining, use_pace, weekdays_only, time_format):
        # Copy mutable containers, not the frozen quota objects inside them.
        signature = () if snapshot is None else (
            tuple(snapshot.limits), tuple(snapshot.quota_groups.items()),
            tuple(snapshot.notes), tuple(snapshot.warnings), show_remaining, use_pace, weekdays_only,
        )
        if signature != self.signature:
            self.rebuild(snapshot, show_remaining, use_pace, weekdays_only, now)
            self.signature = signature
        if self.graph is not None:
            self.graph.now = now
            self.graph.update()
        for reset, widget in self.resets:
            text = reset_text(reset, now, time_format)
            if widget.text() != text:
                widget.setText(text)

    def rebuild(self, snapshot, show_remaining, use_pace, weekdays_only, now):
        self.graph = None
        self.resets.clear()
        while self.count():
            widget = self.takeAt(0).widget()
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        if snapshot is None:
            self.addWidget(label("—"))
            return
        key = self.key
        if use_pace and (points := build_pace_points(key, snapshot)):
            self.graph = PaceGraphWidget(points, show_remaining=show_remaining,
                                         weekdays_only=weekdays_only, now=now)
            self.addWidget(self.graph)
        model_idx = 0
        for quota in snapshot.limits:
            shown_used, shown_rem, exhausted = effective_usage(quota, key, snapshot)
            if shown_used is None:
                row_text = tr("{p0} · 사용률 미제공", p0=quota.label)
            elif exhausted:
                row_text = tr(
                    "{p0} · 사용 {p1:g}% · 남음 {p2:g}% (주간 한도 소진)",
                    p0=quota.label,
                    p1=shown_used,
                    p2=shown_rem,
                )
            else:
                row_text = tr(
                    "{p0} · 사용 {p1:g}% · 남음 {p2:g}%",
                    p0=quota.label,
                    p1=shown_used,
                    p2=shown_rem,
                )
            if quota.detail:
                row_text += f" · {quota.detail}"
            lbl = ClickableLabel(row_text)
            lbl.setToolTip(tr("클릭하여 사용량/잔량 표시 전환"))
            lbl.clicked.connect(self.on_toggle)
            self.addWidget(lbl)

            if shown_used is not None and not use_pace:
                bar = QProgressBar()
                bar.setValue(round(min(shown_rem if show_remaining else shown_used, 100)))
                bar.setTextVisible(False)
                color_hex = limit_color_hex(quota, key, snapshot, model_index=model_idx)
                if quota.key.startswith(("weekly_scoped:", "seven_day_")) and quota.key != "seven_day":
                    model_idx += 1
                bar.setStyleSheet(
                    f"QProgressBar::chunk {{ background-color: {color_hex}; border-radius: 3px; }}"
                )
                self.addWidget(bar)
            if quota.reset_at_utc:
                reset = label()
                self.resets.append((quota.reset_at_utc, reset))
                self.addWidget(reset)
            else:
                self.addWidget(label(tr("초기화 시간 미제공")))
        for note in snapshot.notes + list(dict.fromkeys(snapshot.warnings)):
            self.addWidget(label(note))
