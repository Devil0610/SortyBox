"""Alias-Liste bearbeiten (falsche Interpreten-Schreibweise -> richtige)."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from ..core import aliases
from ..i18n import tr
from .widgets import a11y, button, label


class AliasPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("alias_title"), "h1"))
        lay.addWidget(label(tr("alias_hint"), "muted"))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("alias_wrong"), tr("alias_right")])
        self.table.horizontalHeader().setStretchLastSection(True)
        a11y(self.table, tr("alias_table_name"), tr("alias_table_desc"))
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.b_add = button(tr("alias_add"))
        self.b_del = button(tr("alias_remove"))
        self.b_save = button(tr("alias_save"), "primary")
        for b in (self.b_add, self.b_del, self.b_save):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.msg = label("", "ok")
        lay.addWidget(self.msg)
        self.b_add.clicked.connect(lambda: (self.table.insertRow(self.table.rowCount()), self.table.setCurrentCell(self.table.rowCount() - 1, 0)))
        self.b_del.clicked.connect(self._del)
        self.b_save.clicked.connect(self._save)
        self.load()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()

    def load(self):
        rows = aliases.load_alias_rows()
        self.table.setRowCount(len(rows))
        for i, (a, b) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(a))
            self.table.setItem(i, 1, QTableWidgetItem(b))
        self.msg.setText("")

    def _del(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def _save(self):
        rows = []
        for r in range(self.table.rowCount()):
            a = self.table.item(r, 0)
            b = self.table.item(r, 1)
            rows.append(((a.text() if a else ""), (b.text() if b else "")))
        try:
            aliases.save_alias_rows(rows)
            self.msg.setText("✓ " + tr("alias_saved"))
        except OSError as e:
            QMessageBox.warning(self, tr("app_title"), str(e))
