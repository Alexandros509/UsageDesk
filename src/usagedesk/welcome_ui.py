"""First-launch 2-step onboarding dialog (non-topmost so it never covers the browser).

Flow adapted from Usage4Claude WelcomeView (MIT); see licenses/Usage4Claude-MIT.txt.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .formatting import PROVIDER_NAMES
from .i18n import tr


class WelcomeDialog(QDialog):
    """Two-step onboarding: Welcome -> Quick Service Sign-in, with Skip on every step."""

    def __init__(self, owner, parent=None) -> None:
        super().__init__(parent)
        self.owner = owner
        # Explicitly ordinary window (never stays-on-top) so browser OAuth tabs remain visible.
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        self.setWindowTitle(tr("UsageDesk 시작하기"))
        self.resize(560, 440)

        root = QVBoxLayout(self)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Page 0: Welcome
        page0 = QWidget()
        p0 = QVBoxLayout(page0)
        p0.addStretch()
        title = QLabel(tr("UsageDesk에 오신 것을 환영합니다"))
        font = title.font()
        font.setPointSize(font.pointSize() + 6)
        font.setBold(True)
        title.setFont(font)
        title.setAlignment(Qt.AlignCenter)
        p0.addWidget(title)

        subtitle = QLabel(
            tr(
                "Claude · Codex · Grok · Grok Bot · Antigravity 사용 한도와 자주 여는 프로그램을\n"
                "Windows 바 하나에서 확인하고 관리합니다.\n\n"
                "다음 단계에서 필요한 서비스만 연결하거나 건너뛸 수 있습니다."
            )
        )
        subtitle.setWordWrap(True)
        subtitle.setAlignment(Qt.AlignCenter)
        p0.addWidget(subtitle)
        p0.addStretch()
        self.stack.addWidget(page0)

        # Page 1: Quick connect
        page1 = QWidget()
        p1 = QVBoxLayout(page1)
        header = QLabel(tr("모니터링할 AI 서비스를 연결하세요"))
        hfont = header.font()
        hfont.setPointSize(hfont.pointSize() + 2)
        hfont.setBold(True)
        header.setFont(hfont)
        p1.addWidget(header)
        desc = QLabel(
            tr("브라우저 또는 로컬 CLI로 안전하게 연결합니다. 나중에 사용량 탭에서도 언제든 추가·변경할 수 있습니다.")
        )
        desc.setWordWrap(True)
        p1.addWidget(desc)

        self.status_labels: dict[str, QLabel] = {}
        for key in ("claude", "codex", "grok", "grokbot", "antigravity"):
            row = QHBoxLayout()
            name_lbl = QLabel(PROVIDER_NAMES[key])
            name_lbl.setMinimumWidth(110)
            status_lbl = QLabel("")
            self.status_labels[key] = status_lbl
            btn = QPushButton(tr("연결"))
            btn.clicked.connect(lambda checked=False, k=key: self._connect(k))
            row.addWidget(name_lbl)
            row.addWidget(status_lbl, 1)
            row.addWidget(btn)
            p1.addLayout(row)
        p1.addStretch()
        self.stack.addWidget(page1)

        # Navigation buttons
        nav = QHBoxLayout()
        self.back_btn = QPushButton(tr("이전"))
        self.back_btn.clicked.connect(self._go_back)
        self.skip_btn = QPushButton(tr("건너뛰기"))
        self.skip_btn.clicked.connect(self._finish)
        self.next_btn = QPushButton(tr("다음"))
        self.next_btn.clicked.connect(self._go_next)
        nav.addWidget(self.back_btn)
        nav.addStretch()
        nav.addWidget(self.skip_btn)
        nav.addWidget(self.next_btn)
        root.addLayout(nav)
        self._sync_nav()

    def _refresh_statuses(self) -> None:
        for key, lbl in self.status_labels.items():
            connected = self.owner.usage.sessions[key].tokens is not None
            lbl.setText(tr("연결됨") if connected else tr("미연결"))

    def _connect(self, key: str) -> None:
        self.owner.usage.login(key)
        self._refresh_statuses()

    def _go_back(self) -> None:
        self.stack.setCurrentIndex(0)
        self._sync_nav()

    def _go_next(self) -> None:
        if self.stack.currentIndex() == 0:
            self._refresh_statuses()
            self.stack.setCurrentIndex(1)
            self._sync_nav()
        else:
            self._finish()

    def _finish(self) -> None:
        self.accept()

    def _sync_nav(self) -> None:
        on_setup = self.stack.currentIndex() == 1
        self.back_btn.setVisible(on_setup)
        self.next_btn.setText(tr("완료") if on_setup else tr("다음"))
