"""Index editable fields only. Never copy account data, logs or credential text."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QWidget,
)

from .i18n import tr


def value(control):
    if isinstance(control, QCheckBox):
        return tr('켜짐') if control.isChecked() else tr('꺼짐')
    if isinstance(control, QComboBox):
        return control.currentText()
    if isinstance(control, QKeySequenceEdit):
        return control.keySequence().toString()
    if isinstance(control, QSlider):
        return str(control.value())
    return control.toolTip()


def caption(control):
    if control.accessibleName():
        return control.accessibleName()
    if isinstance(control, (QCheckBox, QPushButton)):
        return control.text()
    parent = control.parentWidget()
    if parent:
        for form in parent.findChildren(QFormLayout):
            label = form.labelForField(control)
            if label:
                return label.text()
        if isinstance(parent, QGroupBox):
            return parent.title()
    return ''


class SettingsSearch(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(tr('설정 검색'))
        self.changed = QCheckBox(tr('변경만 보기'))
        self.changed.setToolTip(tr('저장 전 변경 사항'))
        row.addWidget(self.query, 1)
        row.addWidget(self.changed)
        self.results = QListWidget()
        self.results.hide()
        self.results.setMaximumHeight(140)
        self.results.itemClicked.connect(self.jump)
        self.results.itemActivated.connect(self.jump)
        self.query.textChanged.connect(self.refresh)
        self.query.returnPressed.connect(self.first)
        self.changed.toggled.connect(self.refresh)
        self.baselines = {}
        for index in (2, 3, 5):
            self.capture(index)

    def fields(self, index):
        editor = self.owner._display_editor
        root = editor.tabs if index == 4 else self.owner.tabs.widget(index)
        for kind in (QCheckBox, QComboBox, QSlider, QKeySequenceEdit):
            yield from (c for c in root.findChildren(kind) if not c.property("mirror"))
        if index == 4:
            yield from editor.mode_checks.values()
            yield from editor.color_buttons.values()

    def capture(self, index):
        self.baselines[index] = {w: value(w) for w in self.fields(index)}
        for w in self.baselines[index]:
            if w.property("indexed"):
                continue
            w.setProperty("indexed", True)
            for name in ("currentIndexChanged", "toggled", "valueChanged", "keySequenceChanged", "clicked"):
                if hasattr(w, name):
                    getattr(w, name).connect(self.refresh)
                    break
        self.refresh()

    def refresh(self, *_):
        query = self.query.text().strip().casefold()
        changed = self.changed.isChecked()
        self.results.clear()
        self.targets = []
        self.results.setVisible(changed or bool(query))
        count = sum(value(w) != old for fields in self.baselines.values() for w, old in fields.items())
        edits = sum(value(w) != old for w, old in self.baselines.get(4, {}).items())
        if self.owner._display_editor is None and (changed or query):
            self.owner.reset_display_editor()
            return
        if self.owner._display_editor is not None:
            self.owner.display_editor.pending.setText(tr('저장 전 변경 {p0}개', p0=edits) if edits else '')
        self.changed.setText(tr('변경만 보기') + (f'  ·  {count}' if count else ''))
        if not (changed or query):
            return
        editor = self.owner.display_editor
        for i, (_, name) in self.owner.pages.items():
            if not changed and query in name.casefold():
                self.add(name, (i, -1, None))
        for index, (title, description) in self.owner._page_meta.items():
            if not changed and query in (title+' '+description).casefold():
                self.add(title, (index, -1, None))
            if index not in self.baselines:
                continue
            for control, saved in self.baselines[index].items():
                current = value(control)
                if changed and current == saved:
                    continue
                tab = -1
                if index == 4:
                    tab = next((i for i in range(editor.tabs.count())
                                if editor.tabs.widget(i).isAncestorOf(control)), -1)
                name = caption(control) or title
                section = editor.tabs.tabText(tab) if tab >= 0 else title
                label = section+'   /   '+name+'    '+(saved+' → ' if changed else '')+current
                search = label
                if isinstance(control, QComboBox):
                    search += ' '.join(control.itemText(i) for i in range(control.count()))
                if query in search.casefold():
                    self.add(label, (index, tab, control))
        if not self.targets:
            self.results.addItem(tr('변경 사항 없음') if changed else tr('검색 결과 없음'))
        self.results.setCurrentRow(0)

    def add(self, label, target):
        item = QListWidgetItem(label)
        item.setToolTip(label)
        self.results.addItem(item)
        self.targets.append(target)

    def first(self):
        if self.targets:
            self.jump(self.results.currentItem())

    def jump(self, item):
        row = self.results.row(item)
        if not 0 <= row < len(self.targets):
            return
        index, tab, control = self.targets[row]
        self.query.clear()
        self.changed.setChecked(False)
        self.jumping = True
        try:
            if index == 4:
                ed = self.owner.display_editor
                if control is ed.surface_mode:
                    index = next(i for i, (key, _) in self.owner.pages.items() if key == ed.surface_mode.currentData())
                    tab = -1
                elif tab == 3:
                    index = 11
                elif tab == 1:
                    index = 10 if ed.orbit_controls.isAncestorOf(control) else 12
                elif control in ed.ribbon_placements.values():
                    index = 7 if control is ed.ribbon_placements['mini'] else 8
                elif control is ed.focus:
                    index = 8
                elif control and ed.visual.isAncestorOf(control):
                    index = 13
            if index == 5 and control and any(g.isAncestorOf(control) for g in self.owner.data_page.graph_sections):
                index = 14
            self.owner.navigate(index)
        finally:
            self.jumping = False
        if tab >= 0:
            self.owner.display_editor.tabs.setCurrentIndex(tab)
        if control is not None:
            parent = control.parentWidget()
            while parent:
                if hasattr(parent, 'fold_button') and parent.fold_button.isVisible():
                    parent.fold_button.setChecked(True)
                parent = parent.parentWidget()
        if control is not None and control.isVisible():
            control.setFocus(Qt.OtherFocusReason)
            parent = control.parentWidget()
            while parent:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(control)
                parent = parent.parentWidget()
