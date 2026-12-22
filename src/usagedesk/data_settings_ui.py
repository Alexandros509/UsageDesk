"""Data, refresh cadence, notification thresholds, pace graph, and time format settings tab.

Structure adapted from Usage4Claude DataSettingsView & NotificationSection (MIT);
see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .display_editor import NoWheelComboBox, configure_popup
from .formatting import format_clock_time
from .i18n import tr
from .notifications import (
    THRESHOLD_MAX,
    THRESHOLD_MIN,
    THRESHOLD_STEP,
    NotificationThresholdConfig,
)
from .pace import PaceGraphWidget, PacePoint
from .preferences import AppPreferences


def _slider_row(initial: int) -> tuple[QWidget, QSlider, QLabel]:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    slider = QSlider(Qt.Horizontal)
    slider.setRange(THRESHOLD_MIN // THRESHOLD_STEP, THRESHOLD_MAX // THRESHOLD_STEP)
    slider.setTickInterval(1)
    slider.setSingleStep(1)
    slider.setValue(NotificationThresholdConfig.sanitize_value(initial) // THRESHOLD_STEP)
    value_label = QLabel(f"{slider.value() * THRESHOLD_STEP}%")
    value_label.setMinimumWidth(42)
    slider.valueChanged.connect(lambda v: value_label.setText(f"{v * THRESHOLD_STEP}%"))
    row.addWidget(slider, 1)
    row.addWidget(value_label)
    return holder, slider, value_label


class DataSettingsPage(QWidget):
    """Dedicated tab for refresh strategy, notification thresholds, pace graph, and time format."""

    def __init__(self, owner, parent=None) -> None:
        super().__init__(parent)
        self.owner = owner

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("pageScrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(14)

        # 1. Refresh policy
        refresh_group = QGroupBox(tr("데이터 갱신 주기"))
        refresh_form = QFormLayout(refresh_group)
        refresh_form.setSpacing(10)
        self.refresh_mode = NoWheelComboBox()
        self.refresh_mode.addItem(tr("스마트 자동 조절 (활성 1분 · 유휴 3/5/10분)"), "smart")
        self.refresh_mode.addItem(tr("고정 주기"), "fixed")
        configure_popup(self.refresh_mode)
        refresh_form.addRow(tr("갱신 방식"), self.refresh_mode)

        self.fixed_interval = NoWheelComboBox()
        for secs, label in (
            (60, tr("1분마다")),
            (180, tr("3분마다")),
            (300, tr("5분마다")),
            (600, tr("10분마다")),
        ):
            self.fixed_interval.addItem(label, secs)
        configure_popup(self.fixed_interval)
        refresh_form.addRow(tr("고정 간격"), self.fixed_interval)
        refresh_hint = QLabel(
            tr(
                "스마트 모드는 사용량이 바뀔 때 1분 주기로 조회하고, 변화가 없으면 3·5·10분으로 자동 완화합니다. "
                "초기화 시각 도달 시 +1/+10/+30초 정밀 확인과 절전 복귀 자동 갱신이 동작합니다."
            )
        )
        refresh_hint.setProperty("muted", True)
        refresh_hint.setWordWrap(True)
        refresh_form.addRow(refresh_hint)
        layout.addWidget(refresh_group)

        # 2. Notifications
        notif_group = QGroupBox(tr("사용량 · 초기화 Windows 알림"))
        notif_form = QFormLayout(notif_group)
        notif_form.setSpacing(10)
        self.notif_enabled = QCheckBox(tr("사용량 임계치 알림 사용"))
        self.notif_reset = QCheckBox(tr("한도 초기화 완료 알림 사용"))
        notif_form.addRow(self.notif_enabled)
        notif_form.addRow(self.notif_reset)

        w_5h, self.slider_5h, _ = _slider_row(90)
        w_wl, self.slider_wl, _ = _slider_row(75)
        w_wu, self.slider_wu, _ = _slider_row(90)
        w_el, self.slider_el, _ = _slider_row(75)
        w_eu, self.slider_eu, _ = _slider_row(90)
        notif_form.addRow(tr("5시간 한도 알림"), w_5h)
        notif_form.addRow(tr("주간 한도 1차 알림"), w_wl)
        notif_form.addRow(tr("주간 한도 2차 알림"), w_wu)
        notif_form.addRow(tr("추가 사용량 · 크레딧 1차"), w_el)
        notif_form.addRow(tr("추가 사용량 · 크레딧 2차"), w_eu)
        layout.addWidget(notif_group)

        # 3. Graph & Time format
        viz_group = QGroupBox(tr("상세 그래프 및 시간 형식"))
        viz_form = QFormLayout(viz_group)
        viz_form.setSpacing(10)
        now = datetime.now(UTC)
        self.sample_graph = PaceGraphWidget([
            PacePoint('circle', 42, now+timedelta(hours=3), 18000, '#28b4a0', '5h'),
            PacePoint('circle', 64, now+timedelta(days=3), 604800, '#6791ec', '7d'),
        ], now=now)
        self.sample_bar = QProgressBar()
        self.sample_bar.setValue(42)
        self.sample_bar.setFormat('5h   42%')
        self.graph_row = QHBoxLayout()
        self.graph_row.addWidget(viz_group, 1)
        sample = QGroupBox(tr('그래프 미리보기'))
        self.graph_row.addWidget(sample, 1)
        sample_layout = QFormLayout(sample)
        self.provider = NoWheelComboBox()
        from .quota_view import SERVICES
        for key, name in SERVICES.items():
            self.provider.addItem(name, key)
        self.provider.setProperty('mirror', True)
        sample_layout.addRow(tr('예시 데이터'), self.provider)
        self.provider.currentIndexChanged.connect(self.update_sample)
        sample_layout.addRow(self.sample_bar)
        sample_layout.addRow(self.sample_graph)
        self.graph_style = NoWheelComboBox()
        self.graph_style.addItem(tr("표준 막대 (진행률)"), "ring")
        self.graph_style.addItem(tr("페이스 그래프 (시간 대비 소모 속도)"), "pace")
        configure_popup(self.graph_style)
        viz_form.addRow(tr("상세 그래프"), self.graph_style)

        self.pace_weekdays = QCheckBox(tr("주간 한도 페이스 계산에서 주말 제외 (평일 전용)"))
        viz_form.addRow(self.pace_weekdays)

        self.time_format = NoWheelComboBox()
        self.time_format.addItem(tr("시스템 기본"), "system")
        self.time_format.addItem(tr("12시간제 (AM/PM)"), "12h")
        self.time_format.addItem(tr("24시간제"), "24h")
        configure_popup(self.time_format)
        viz_form.addRow(tr("시간 표시 형식"), self.time_format)

        self.time_preview = QLabel("")
        self.time_preview.setProperty("muted", True)
        viz_form.addRow(tr("미리보기"), self.time_preview)
        layout.addLayout(self.graph_row)

        # 4. Codex reset announcement (Beta, Opt-in)
        self.codex_ann_group = QGroupBox(tr("Codex 글로벌 리셋 예고 (Beta · 선택 기능)"))
        ann_layout = QVBoxLayout(self.codex_ann_group)
        ann_layout.setSpacing(8)
        self.codex_announcement = QCheckBox(
            tr("외부 커뮤니티(codex-reset.com)의 공식 글로벌 리셋 예고 배지 표시")
        )
        ann_hint = QLabel(
            tr(
                "기본값은 꺼짐입니다. 켜면 Codex 연결 시에만 제한된 주기로 조회하며, "
                "네트워크 오류가 발생해도 사용량 화면을 방해하지 않습니다."
            )
        )
        ann_hint.setProperty("muted", True)
        ann_hint.setWordWrap(True)
        ann_layout.addWidget(self.codex_announcement)
        ann_layout.addWidget(ann_hint)
        layout.addWidget(self.codex_ann_group)
        self.graph_sections = (viz_group, sample, self.codex_ann_group)
        self.alert_sections = (refresh_group, notif_group)

        layout.addStretch()
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        footer = QFrame()
        footer.setObjectName("footerBar")
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(24, 12, 24, 12)
        self.status_label = QLabel("")
        self.status_label.setProperty("muted", True)
        self.status_label.setWordWrap(True)
        bottom.addWidget(self.status_label, 1)
        self.save_btn = QPushButton(tr("저장"))
        self.save_btn.setProperty("variant", "primary")
        self.save_btn.clicked.connect(self.save)
        bottom.addWidget(self.save_btn)
        root.addWidget(footer)

        self.refresh_mode.currentIndexChanged.connect(self._sync_controls)
        self.notif_enabled.toggled.connect(self._sync_controls)
        self.graph_style.currentIndexChanged.connect(self._sync_controls)
        self.pace_weekdays.toggled.connect(self._sync_controls)
        self.time_format.currentIndexChanged.connect(self._update_time_preview)
        self.load_from_owner()
        self.update_sample()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'graph_row'):
            self.graph_row.setDirection(QHBoxLayout.LeftToRight if self.width() >= 830 else QHBoxLayout.TopToBottom)

    def update_sample(self):
        now = datetime.now(UTC)
        short, week = ((42, 64), (38, 29), (57, 44), (None, 18))[self.provider.currentIndex()]
        self.sample_graph.points = [
            PacePoint('circle', amount, now+timedelta(seconds=seconds*.6), seconds, color, label)
            for amount, seconds, color, label in (
                (short, 18000, '#28b4a0', '5h'), (week, 604800, '#6791ec', '7d'))
            if amount is not None
        ]
        self.sample_graph.now = now
        self.sample_graph.update()
        self.sample_bar.setValue(short if short is not None else week)
        self.sample_bar.setFormat((f'5h   {short}%   ·   ' if short is not None else '') + f'7d   {week}%')

    def show_graph(self, graph):
        for section in self.graph_sections:
            section.setVisible(graph)
        for section in self.alert_sections:
            section.setVisible(not graph)

    def load_from_owner(self) -> None:
        prefs: AppPreferences = self.owner.prefs
        ncfg: NotificationThresholdConfig = self.owner.usage.notifications.config
        self.refresh_mode.setCurrentIndex(max(0, self.refresh_mode.findData(prefs.refresh_mode)))
        self.fixed_interval.setCurrentIndex(
            max(0, self.fixed_interval.findData(prefs.fixed_interval))
        )
        self.graph_style.setCurrentIndex(max(0, self.graph_style.findData(prefs.graph_style)))
        self.pace_weekdays.setChecked(prefs.pace_weekdays_only)
        self.time_format.setCurrentIndex(max(0, self.time_format.findData(prefs.time_format)))
        self.codex_announcement.setChecked(prefs.codex_announcement_enabled)

        self.notif_enabled.setChecked(ncfg.enabled)
        self.notif_reset.setChecked(ncfg.reset_enabled)
        self.slider_5h.setValue(ncfg.five_hour // THRESHOLD_STEP)
        self.slider_wl.setValue(ncfg.weekly_lower // THRESHOLD_STEP)
        self.slider_wu.setValue(ncfg.weekly_upper // THRESHOLD_STEP)
        self.slider_el.setValue(ncfg.extra_lower // THRESHOLD_STEP)
        self.slider_eu.setValue(ncfg.extra_upper // THRESHOLD_STEP)
        self._sync_controls()
        self._update_time_preview()

    def _sync_controls(self) -> None:
        self.fixed_interval.setEnabled(self.refresh_mode.currentData() == "fixed")
        enabled = self.notif_enabled.isChecked()
        for w in (
            self.notif_reset,
            self.slider_5h,
            self.slider_wl,
            self.slider_wu,
            self.slider_el,
            self.slider_eu,
        ):
            w.setEnabled(enabled)
        pace = self.graph_style.currentData() == "pace"
        self.pace_weekdays.setEnabled(pace)
        self.sample_graph.setVisible(pace)
        self.sample_graph.weekdays_only = self.pace_weekdays.isChecked()
        self.sample_graph.update()
        self.sample_bar.parentWidget().layout().setRowVisible(self.sample_bar, not pace)

    def _update_time_preview(self) -> None:
        fmt = self.time_format.currentData() or "system"
        self.time_preview.setText(format_clock_time(datetime.now(UTC), fmt, include_date=True))

    def save(self) -> None:
        prefs = replace(
            self.owner.prefs,
            refresh_mode=self.refresh_mode.currentData() or "smart",
            fixed_interval=int(self.fixed_interval.currentData() or 180),
            graph_style=self.graph_style.currentData() or "ring",
            pace_weekdays_only=self.pace_weekdays.isChecked(),
            time_format=self.time_format.currentData() or "system",
            codex_announcement_enabled=self.codex_announcement.isChecked(),
            onboarding_completed=self.owner.prefs.onboarding_completed,
            acknowledged_version=self.owner.prefs.acknowledged_version,
        ).sanitized()
        ncfg = NotificationThresholdConfig(
            enabled=self.notif_enabled.isChecked(),
            reset_enabled=self.notif_reset.isChecked(),
            five_hour=self.slider_5h.value() * THRESHOLD_STEP,
            weekly_lower=self.slider_wl.value() * THRESHOLD_STEP,
            weekly_upper=self.slider_wu.value() * THRESHOLD_STEP,
            extra_lower=self.slider_el.value() * THRESHOLD_STEP,
            extra_upper=self.slider_eu.value() * THRESHOLD_STEP,
        ).sanitized()
        try:
            self.owner.apply_data_preferences(prefs, ncfg)
            self.load_from_owner()
            if hasattr(self.owner, "search"):
                self.owner.search.capture(5)
            self.status_label.setText(tr("데이터·알림 설정을 저장했습니다."))
        except OSError as exc:
            self.status_label.setText(str(exc))
