"""Service groups and independent CLI sign-ins."""
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from .ports import ProviderError
from .profiles import COLORS, SERVICES, environment
from .profiles import local as L


class Rows(QTreeWidget):
    def dropEvent(self, event):
        target = self.itemAt(event.position().toPoint())
        item = self.currentItem()
        if target and item and target.parent() and target.parent() is item.parent():
            self.window().move_row(item.row, target.parent().indexOfChild(target))
        event.ignore()


class AccountDialog(QDialog):
    def __init__(self, pane):
        super().__init__(pane)
        self.book = pane.profiles
        self.pane = pane
        self.setWindowTitle(L('계정 관리', 'Manage accounts'))
        self.resize(830, 466)
        layout = QVBoxLayout(self)
        self.note = QLabel(L('기본 계정은 기존 로그인을 유지합니다. 추가 계정은 별도 CLI 폴더를 사용합니다.',
                             'Additional accounts use separate CLI folders. Default sign-ins are unchanged.'))
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.tools = QHBoxLayout()
        layout.addLayout(self.tools)
        self.tree = Rows()
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels([L('서비스 · 계정', 'Service · account'), L('5h 잔량', '5h left'), L('7d 잔량', '7d left'),
                                    L('상태', 'Status'), L('대표', 'Primary'), ''])
        for i, w in enumerate([235, 70, 70, 170, 70]):
            self.tree.setColumnWidth(i, w)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setIndentation(16)
        layout.addWidget(self.tree)
        done = QDialogButtonBox(QDialogButtonBox.Close)
        done.rejected.connect(self.reject)
        layout.addWidget(done)
        self.build()
        pane.changed.connect(self.refresh)

    def build(self):
        closed = {k for k, t in getattr(self, 'groups', {}).items() if not t.isExpanded()}
        self.tree.clear()
        self.groups, self.items = {}, {}
        for key, name in SERVICES.items():
            title = QTreeWidgetItem(self.tree, [name])
            self.groups[key] = title
            if key in ('antigravity', 'grok'):
                title.setText(3, L('실험적 다중 계정', 'Experimental'))
            add = QPushButton(L('＋ 계정 추가', '+ Add account'))
            add.clicked.connect(lambda _, k=key: self.edit(k))
            self.tree.setItemWidget(title, 5, add)
            for row in self.book.rows_for(key):
                item = QTreeWidgetItem(title, ['●  ' + row.name])
                item.row = row
                tint = QColor(row.color)
                light = self.palette().base().color().lightness() > 128
                item.setForeground(0, tint.darker(165) if light else tint)
                self.items[row.uid] = item
                menu = QPushButton(L('관리  …', 'Manage  …'))
                menu.clicked.connect(lambda _, a=row, b=menu: self.menu(a, b))
                self.tree.setItemWidget(item, 5, menu)
            title.setExpanded(key not in closed)
        self.refresh()

    def refresh(self):
        from .usage_ui import MESSAGES
        for uid, item in self.items.items():
            a = item.row
            pair = self.book.pair(a)
            for i, q in enumerate((pair.five, pair.week), 1):
                item.setText(i, '—' if not q or q.remaining_percent is None else f'{q.remaining_percent:.1f}%')
            err = self.book.error(a)
            status = (L('일시 정지', 'Paused') if not a.enabled else
                      L('조회 중', 'Checking') if uid in self.pane.tasks else
                      L('확인 필요', 'Check link') if err else
                      L('연결됨', 'Connected') if pair.snapshot else L('대기', 'Waiting'))
            if err == 'DUPLICATE_ACCOUNT':
                status = L('중복 계정', 'Duplicate account')
            item.setText(3, status)
            item.setToolTip(3, MESSAGES.get(err, status))
            color = QColor('#e59352' if err else '#29aa92' if a.enabled else '#8290a2')
            item.setForeground(3, color.darker(150) if self.palette().base().color().lightness() > 128 else color)
            item.setText(4, '★' if self.book.settings.get(a.provider, a.provider) == uid else '')
        if self.book.broken:
            self.note.setText(MESSAGES['STORAGE_ERROR'])

    def commit(self, rows, settings=None):
        try:
            self.book.save(rows, settings)
        except (ProviderError, ValueError, OSError):
            QMessageBox.warning(self, 'UsageDesk', L('저장 실패 · 별칭 중복 또는 폴더 권한을 확인하세요.',
                                                    'Save failed. Check duplicate names and folder permissions.'))
            return False
        self.build()
        return True

    def move_row(self, a, index):
        group = self.book.rows_for(a.provider)
        if 0 <= index < len(group):
            group.remove(a)
            group.insert(index, a)
            queue = iter(group)
            self.commit([next(queue) if x.provider == a.provider else x for x in self.book.rows])

    def menu(self, a, button):
        menu = QMenu(self)
        index = self.book.rows_for(a.provider).index(a)
        menu.addAction(L('이름 · 색상', 'Name · color'), lambda: self.edit(a.provider, a))
        menu.addAction(L('대표 지정', 'Set primary'), lambda: self.commit(
            self.book.rows, {**self.book.settings, a.provider: a.uid})).setEnabled(a.enabled)
        menu.addAction(L('위로', 'Move up'), lambda: self.move_row(a, index - 1))
        menu.addAction(L('아래로', 'Move down'), lambda: self.move_row(a, index + 1))
        menu.addAction(L('일시 정지', 'Pause') if a.enabled else L('재개', 'Resume'),
                       lambda: self.commit([replace(x, enabled=not x.enabled) if x == a else x
                                            for x in self.book.rows]))
        menu.addAction(L('새로고침', 'Refresh'), lambda: self.pane.refresh(a.provider, True)
                       if a.original else self.book.poll(True, a.uid)).setEnabled(a.enabled)
        menu.addAction(L('연결 / 다시 연결', 'Connect / reconnect'),
                       lambda: self.pane.login(a.provider) if a.original else self.link(a))
        menu.addAction(L('연결 해제', 'Disconnect'), lambda: self.remove(a))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def remove(self, a):
        if QMessageBox.question(self, 'UsageDesk', L('연결을 해제할까요? CLI 로그인 폴더는 유지됩니다.',
                                                    'Disconnect? The CLI sign-in folder will remain.')) != QMessageBox.Yes:
            return
        if a.original:
            self.pane.disconnect(a.provider)
        else:
            settings = dict(self.book.settings)
            if settings.get(a.provider) == a.uid:
                settings.pop(a.provider)
            self.commit([x for x in self.book.rows if x != a], settings)

    def edit(self, provider, row=None):
        dialog = QDialog(self)
        dialog.setWindowTitle(SERVICES[provider])
        form = QFormLayout(dialog)
        name = QLineEdit(row.name if row else '')
        name.setMaxLength(24)
        form.addRow(L('별칭', 'Alias'), name)
        colors = QComboBox()
        for i, color in enumerate(COLORS):
            colors.addItem('●  ' + color)
            colors.setItemData(i, QColor(color), Qt.ForegroundRole)
        colors.setCurrentIndex(COLORS.index(row.color) if row else len(self.book.rows_for(provider)) % 8)
        form.addRow(L('색상', 'Color'), colors)
        if not row:
            note = QLabel(L('다음 단계에서 별도 프로필에 로그인하세요. 같은 서비스의 동일 계정은 중복 등록하지 마세요.',
                            'Sign in to a separate profile next. Do not link the same account twice.'))
            note.setWordWrap(True)
            form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if not dialog.exec():
            return
        alias, color = name.text().strip(), COLORS[colors.currentIndex()]
        if row:
            self.commit([replace(a, name=alias, color=color) if row == a else a for a in self.book.rows])
        else:
            try:
                self.link(self.book.new(provider, alias, color))
            except ValueError:
                QMessageBox.warning(self, 'UsageDesk', L('중복되지 않는 별칭을 입력하세요.', 'Enter a unique alias.'))

    def link(self, row):
        from .usage_ui import CliLoginDialog
        try:
            folder = self.book.home(row)
        except (ProviderError, OSError):
            QMessageBox.warning(self, 'UsageDesk', L('독립 폴더 생성 실패', 'Cannot create a private folder'))
            return
        dialog = CliLoginDialog(row.provider, self, row.path)
        dialog.profile_env = environment(row.provider, folder)
        dialog.profile_dir = str(folder)
        dialog.setWindowTitle(SERVICES[row.provider] + ' · ' + row.name)
        dialog.status.setText(L('별도 프로필입니다. 로그인 버튼으로 해당 계정에 먼저 로그인하세요.',
                                'Separate profile. Sign in using the login button first.'))
        dialog.connect_button.setText(L('이 프로필 연결', 'Link this profile'))
        if dialog.exec():
            new = replace(row, path=str(dialog.cli_path), enabled=True)
            rows = [new if a == row else a for a in self.book.rows]
            if row not in rows and new not in rows:
                rows.append(new)
            if self.commit(rows):
                self.book.restart(row.uid)
                self.book.poll(True, row.uid)
        dialog.deleteLater()
