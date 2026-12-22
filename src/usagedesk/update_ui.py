"""Update controls and non-blocking handoff to the Windows installer."""
import sys
from contextlib import suppress
from dataclasses import replace
from threading import Event

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .adapters import portable
from .adapters.channels import CheckFailure, ReleaseChecker
from .adapters.github import api_rows
from .i18n import tr
from .rules.versioning import RELEASES_WEB_URL


class UpdatePanel(QWidget):
    progress = Signal(int, int)

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.owner = page.owner
        self.data = self.owner.store.directory
        self.checker = (ReleaseChecker() if getattr(sys, "frozen", False)
                        else ReleaseChecker(lambda: api_rows(__version__)))
        self.active = None
        self.stage = None
        self.cancelled = Event()
        self.manual = False
        self.process = None
        self.timer = QTimer(self, interval=86400000)
        self.timer.timeout.connect(self.check)
        self.wait = QTimer(self, interval=200)
        self.wait.timeout.connect(self.poll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.controls = {}
        grid = QGridLayout()
        for i, (name, title) in enumerate((
            ("update_startup", tr("시작할 때 확인")),
            ("update_daily", tr("24시간마다 확인")),
            ("update_download", tr("자동 다운로드 (설치는 직접 승인)")),
            ("update_beta", tr("시험판도 받기")),
        )):
            box = self.controls[name] = QCheckBox(title)
            box.setChecked(getattr(self.owner.prefs, name))
            box.toggled.connect(lambda on, key=name: self.save(key, on))
            grid.addWidget(box, i // 2, i % 2)
        layout.addLayout(grid)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setMaximumHeight(106)
        self.notes.hide()
        layout.addWidget(self.notes)
        self.meter = QProgressBar()
        self.meter.hide()
        self.progress.connect(self.show_progress)
        layout.addWidget(self.meter)
        row = QHBoxLayout()
        self.action = QPushButton()
        self.action.clicked.connect(self.act)
        self.action.hide()
        self.later = QPushButton(tr("나중에"))
        self.later.clicked.connect(self.defer)
        self.later.hide()
        self.web = QPushButton(tr("GitHub에서 보기"))
        self.web.clicked.connect(self.open_web)
        self.web.hide()
        for b in (self.action, self.later, self.web):
            row.addWidget(b)
        row.addStretch()
        layout.addLayout(row)
        self.page.update_status.setTextFormat(Qt.PlainText)

    def start(self):
        if not portable.supported():
            return
        if self.owner.prefs.update_daily:
            self.timer.start()
        failed = self.data / "updates" / "failed"
        if failed.exists():
            self.status(tr("새 버전을 시작하지 못해 이전 버전으로 복구했습니다."))
            self.owner.show_tray_notification(tr("업데이트 확인"), self.page.update_status.text())
        if self.owner.prefs.update_startup:
            QTimer.singleShot(5000, self, lambda: self.owner.prefs.update_startup and not self.manual and self.check())

    def status(self, text):
        self.page.set_update_status(text)

    def save(self, key, on):
        prefs = replace(self.owner.prefs, **{key: on})
        try:
            self.owner.pref_store.save(prefs)
        except OSError:
            self.sync()
            self.status(tr("표시 설정을 저장할 수 없습니다."))
            return
        self.owner.prefs = prefs
        self.sync()
        if key == "update_beta":
            self.clear()
            self.status(tr("업데이트 확인"))

    def sync(self):
        for key, box in self.controls.items():
            box.blockSignals(True)
            box.setChecked(getattr(self.owner.prefs, key))
            box.blockSignals(False)
        if self.owner.prefs.update_daily and portable.supported():
            self.timer.start()
        else:
            self.timer.stop()

    def clear(self):
        if self.stage:
            with suppress(OSError, ValueError):
                portable.discard(self.stage)
            self.stage = None
        self.owner.latest_update = None
        self.owner.update_action.setText(tr("업데이트 확인"))
        for w in (self.notes, self.action, self.later, self.web, self.meter):
            w.hide()

    def busy(self, state):
        self.active = state
        self.page.check_update_btn.setEnabled(not state)
        self.controls["update_beta"].setEnabled(not state)
        self.action.setEnabled(state != "install")
        self.later.setVisible(bool(self.stage and not state))

    def check(self, manual=False):
        if self.active or self.owner.quitting:
            return
        if self.stage:
            if manual:
                self.ready()
            return
        self.manual = manual
        self.clear()
        self.busy("check")
        self.status(tr("최신 버전을 확인하는 중…"))
        channel = "beta" if self.owner.prefs.update_beta else "stable"
        self.owner.submit(("update_check", None), lambda: self.checker.check(__version__, channel))

    def checked(self, info, error):
        self.busy(None)
        if isinstance(info, CheckFailure) or error:
            self.status(info.message if isinstance(info, CheckFailure)
                        else tr("업데이트 정보를 읽을 수 없습니다."))
            self.web.show()
            return
        if not info:
            message = (tr("정식·시험판 채널에 새 버전이 없습니다.") if self.owner.prefs.update_beta
                       else tr("정식 채널에 새 버전이 없습니다."))
            self.status(tr("최근 확인 결과 · {p0}", p0=message) if self.checker.cached else message)
            return
        if not self.manual:
            failed = self.data / "updates" / "failed"
            if failed.exists() and failed.read_text("utf8", errors="replace") == info.version:
                self.status(tr("이 버전은 복구 후 자동 설치 대상에서 제외했습니다."))
                return
        self.owner.latest_update = info
        if self.manual:
            try:
                prefs = replace(self.owner.prefs, acknowledged_version=info.version)
                self.owner.pref_store.save(prefs)
                self.owner.prefs = prefs
            except OSError:
                self.owner.statusBar().showMessage(tr("표시 설정을 저장할 수 없습니다."))
        self.notes.setPlainText(info.notes)
        self.notes.setVisible(bool(info.notes))
        self.web.show()
        self.status(tr("새 버전 사용 가능: UsageDesk {p0}", p0=info.version))
        if portable.supported():
            self.action.setText(tr("다운로드 및 검증"))
            self.action.show()
            if self.owner.prefs.update_download or portable.cached(self.data, info.version):
                self.download()
        self.owner.update_action.setText(tr("● 업데이트 확인 (새 버전)") if self.owner.has_unacknowledged_update() else tr("업데이트 확인"))
        self.owner.bar.refresh()
        if self.manual:
            QTimer.singleShot(0, self, lambda: self.page.language_scroll.ensureWidgetVisible(self.action))
        if not self.manual and self.owner.has_unacknowledged_update():
            self.owner.show_tray_notification(tr("업데이트 확인"), self.page.update_status.text())

    def open_web(self):
        info = self.owner.latest_update
        QDesktopServices.openUrl(QUrl(info.url if info else RELEASES_WEB_URL))

    def act(self):
        if self.active == "download":
            self.cancelled.set()
            self.action.setEnabled(False)
        elif not self.active and self.owner.latest_update:
            if self.stage:
                self.install()
            else:
                self.download()

    def download(self):
        self.cancelled.clear()
        self.busy("download")
        self.action.setText(tr("취소"))
        self.meter.setRange(0, 0)
        self.meter.show()
        self.status(tr("업데이트를 다운로드하고 서명을 확인하는 중…"))
        version = self.owner.latest_update.version
        self.owner.submit(("update_download", None), lambda: portable.prepare(
            self.data, version, self.cancelled, self.progress.emit))

    def show_progress(self, count, size):
        self.meter.setRange(0, size)
        self.meter.setValue(count)
        self.meter.setFormat(f"{count/1048576:.1f} / {size/1048576:.1f} MB  ·  %p%")

    def downloaded(self, stage, error):
        self.busy(None)
        self.meter.hide()
        if error or not stage or self.cancelled.is_set():
            if stage:
                with suppress(OSError, ValueError):
                    portable.discard(stage)
            self.action.setText(tr("다시 다운로드"))
            self.status(tr("다운로드를 취소했습니다.") if self.cancelled.is_set()
                        else tr("다운로드 또는 서명 검증 실패 · 설치하지 않았습니다."))
            return
        self.stage = stage
        self.ready()

    def ready(self):
        self.status(tr("UsageDesk {p0} 검증 완료 · 재시작하면 설치됩니다.", p0=self.owner.latest_update.version))
        self.notes.setVisible(bool(self.notes.toPlainText()))
        self.action.setText(tr("업데이트 및 재시작"))
        self.later.show()

    def defer(self):
        self.notes.hide()
        self.later.hide()

    def install(self):
        if QMessageBox.question(self, tr("업데이트 확인"),
                tr("설정을 백업하고 UsageDesk를 종료한 뒤 새 버전을 설치할까요?")) != QMessageBox.Yes:
            return
        try:
            self.process = portable.launch(self.stage, self.owner.latest_update.version, self.data)
        except (ValueError, OSError):
            self.status(tr("설치 폴더 및 쓰기 권한을 확인하거나 수동으로 설치하세요."))
            return
        self.busy("install")
        self.status(tr("설치 파일 준비 중…"))
        self.wait.start()

    def poll(self):
        if self.process.poll() is not None:
            self.wait.stop()
            self.busy(None)
            self.status(tr("설치 준비 실패 · 이전 버전을 유지합니다."))
        elif (self.stage / "prepared").is_file():
            self.wait.stop()
            try:
                (self.stage / "approved").touch()
            except OSError:
                self.status(tr("설치 준비 실패 · 이전 버전을 유지합니다."))
                self.busy(None)
                return
            self.owner.quit()
