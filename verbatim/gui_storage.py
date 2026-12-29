# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Storage & clean-up page (3.12): everything VERBATIM keeps, how big it is, and a safe way to delete it."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import qt_workers
from . import ui_theme as th
from .gui_voiceover import _card, _Job, _label, _t


class _SizeItem(QTableWidgetItem):
    def __init__(self, n: int):
        from .storage import human

        super().__init__(human(n))
        self.n = n
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        return self.n < getattr(other, "n", 0)


class StoragePage(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.items = []
        self.thread = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        c = _card()
        cv = QVBoxLayout(c)
        cv.setContentsMargins(18, 16, 18, 16)
        cv.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_label("Storage & clean-up", "h2"))
        self.total = _label("", "hint")
        head.addWidget(self.total, 1)
        self.scan_btn = QPushButton("  Rescan")
        self.scan_btn.setObjectName("ghost")
        self.scan_btn.setIcon(th.icon("refresh", _t()["ink"], 15))
        self.scan_btn.clicked.connect(self.refresh)
        head.addWidget(self.scan_btn)
        cv.addLayout(head)
        self.chips = QHBoxLayout()
        cv.addLayout(self.chips)
        f = QHBoxLayout()
        self.group = QComboBox()
        self.group.addItem("Everything", "")
        for g in ("Work", "Library", "Cache", "Engines & models"):
            self.group.addItem(g, g)
        self.group.currentIndexChanged.connect(self.fill)
        f.addWidget(self.group)
        self.q = QLineEdit()
        self.q.setObjectName("search")
        self.q.setPlaceholderText("Filter by name or type…")
        self.q.textChanged.connect(self.fill)
        f.addWidget(self.q, 1)
        f.addWidget(_label("Older than", "sub"))
        self.days = QSpinBox()
        self.days.setRange(0, 3650)
        self.days.setSuffix(" days")
        self.days.setValue(0)
        self.days.valueChanged.connect(self.fill)
        f.addWidget(self.days)
        cv.addLayout(f)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["", "Name", "Type", "Size", "Last changed", "Used by", "Note"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for col in (0, 2, 3, 4):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Interactive)
        hh.setSectionResizeMode(6, QHeaderView.Interactive)
        self.table.setColumnWidth(5, 200)
        self.table.setColumnWidth(6, 220)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.itemChanged.connect(lambda _i: self._update_selection())
        cv.addWidget(self.table, 1)
        act = QHBoxLayout()
        for text, fn, tip in (
                ("Select old work", self.select_old, "Work and caches older than the number of days set above "
                                                     "(60 if none), not used by anything"),
                ("Select unused voices", self.select_unused, "Learned and designed voices no character or "
                                                             "voiceover uses"),
                ("Select caches", self.select_caches, "Re-take caches and temporary files — always safe"),
                ("Clear selection", self.clear_sel, "")):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            act.addWidget(b)
        act.addStretch()
        self.sel = _label("", "hint")
        act.addWidget(self.sel)
        self.open_btn = QPushButton("Show in folder")
        self.open_btn.setObjectName("ghost")
        self.open_btn.clicked.connect(self.open_folder)
        act.addWidget(self.open_btn)
        self.del_btn = QPushButton("  Delete selected")
        self.del_btn.setObjectName("danger")
        self.del_btn.setIcon(th.icon("trash", "#FFFFFF", 15))
        self.del_btn.clicked.connect(self.delete_selected)
        act.addWidget(self.del_btn)
        cv.addLayout(act)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setVisible(False)
        cv.addWidget(self.bar)
        v.addWidget(c, 1)
        self._checked: set[str] = set()

    # ---------------------------------------------------------------- scanning
    def refresh(self):
        if self.thread and self.thread.isRunning():
            return
        self.bar.setVisible(True)
        self.scan_btn.setEnabled(False)
        out = self.w.s.output_dir

        def work(_p):
            from . import storage

            return storage.scan(out)
        self.job = _Job(work)

        def done(items, err):
            self.bar.setVisible(False)
            self.scan_btn.setEnabled(True)
            if err:
                self.total.setText("Could not scan: " + err)
                return
            self.items = items or []
            ids = {i.id for i in self.items}
            self._checked &= ids
            self.summary()
            self.fill()
        qt_workers.connect_main(self.job.done, done)
        self.thread = qt_workers.start(self.job, self.job.run, [self.job.done])

    def summary(self):
        from .storage import human, totals

        while self.chips.count():
            it = self.chips.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        t = totals(self.items)
        for g, n in t.items():
            b = QPushButton(f"{g.replace('&', '&&')}  ·  {human(n)}")
            b.setObjectName("chapter")
            b.clicked.connect(lambda _=False, g=g: self.group.setCurrentIndex(self.group.findData(g)))
            self.chips.addWidget(b)
        self.chips.addStretch()
        self.total.setText(f"{len(self.items)} items · {human(sum(t.values()))} in total · output folder "
                           f"{self.w.s.output_dir}")

    def visible(self):
        g = self.group.currentData() or ""
        q = self.q.text().strip().lower()
        d = self.days.value()
        return [i for i in self.items if (not g or i.group == g) and
                (not q or q in i.name.lower() or q in i.kind.lower()) and (not d or i.age_days >= d)]

    def fill(self, *_):
        rows = self.visible()
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, it in enumerate(rows):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Checked if it.id in self._checked else Qt.Unchecked)
            chk.setData(Qt.UserRole, it.id)
            self.table.setItem(r, 0, chk)
            name = QTableWidgetItem(it.name)
            name.setToolTip(it.path)
            self.table.setItem(r, 1, name)
            self.table.setItem(r, 2, QTableWidgetItem(f"{it.kind} · {it.group}"))
            self.table.setItem(r, 3, _SizeItem(it.size))
            when = datetime.fromtimestamp(it.modified).strftime("%Y-%m-%d") if it.modified else ""
            self.table.setItem(r, 4, QTableWidgetItem(when))
            used = QTableWidgetItem(", ".join(it.used_by[:3]) + (" …" if len(it.used_by) > 3 else "") or "—")
            used.setToolTip("\n".join(it.used_by))
            self.table.setItem(r, 5, used)
            self.table.setItem(r, 6, QTableWidgetItem(it.note))
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        self._update_selection()

    # ---------------------------------------------------------------- selection
    def _update_selection(self):
        from .storage import human

        for r in range(self.table.rowCount()):
            c = self.table.item(r, 0)
            if c is None:
                continue
            iid = c.data(Qt.UserRole)
            (self._checked.add if c.checkState() == Qt.Checked else self._checked.discard)(iid)
        chosen = [i for i in self.items if i.id in self._checked]
        self.sel.setText(f"{len(chosen)} selected · {human(sum(i.size for i in chosen))}" if chosen else "")
        self.del_btn.setEnabled(bool(chosen))

    def _select(self, items):
        self._checked |= {i.id for i in items}
        self.fill()

    def select_old(self):
        from .storage import suggest_old

        self._select(suggest_old(self.items, self.days.value() or 60))

    def select_unused(self):
        from .storage import unused_voices

        self._select(unused_voices(self.items))

    def select_caches(self):
        self._select([i for i in self.items if i.group == "Cache"])

    def clear_sel(self):
        self._checked.clear()
        self.fill()

    def open_folder(self):
        r = self.table.currentRow()
        if r < 0:
            return
        iid = self.table.item(r, 0).data(Qt.UserRole)
        it = next((i for i in self.items if i.id == iid), None)
        if it:
            p = Path(it.path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))

    # ---------------------------------------------------------------- deleting
    def delete_selected(self):
        from . import storage

        chosen = [i for i in self.items if i.id in self._checked]
        if not chosen:
            return
        used = [i for i in chosen if i.used_by]
        dlg = QDialog(self)
        dlg.setWindowTitle("Delete")
        lay = QVBoxLayout(dlg)
        lay.addWidget(_label(f"Delete {len(chosen)} item(s) — {storage.human(sum(i.size for i in chosen))}?", "h3"))
        names = "\n".join(f"• {i.name} ({i.kind})" for i in chosen[:12]) + ("\n…" if len(chosen) > 12 else "")
        lay.addWidget(_label(names, "hint", wrap=True))
        if used:
            lay.addWidget(_label("Still in use: " + "; ".join(f"{i.name} — {', '.join(i.used_by[:2])}"
                                                              for i in used[:5]) +
                                 ". Characters and voiceovers that use them will need another voice.", "hint",
                                 wrap=True))
        perm = QCheckBox("Delete permanently (skip the Trash — cannot be undone)")
        if any(i.group == "Engines & models" for i in chosen):
            lay.addWidget(_label("Engines and models are downloaded again automatically the next time you use "
                                 "that feature.", "hint", wrap=True))
        lay.addWidget(perm)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Delete")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        if perm.isChecked() and QMessageBox.question(
                self, "Delete permanently", "These items will be gone for good. Continue?") != QMessageBox.Yes:
            return
        out = self.w.s.output_dir
        permanent = perm.isChecked()
        self.bar.setVisible(True)
        self.del_btn.setEnabled(False)

        def work(_p):
            return storage.delete(chosen, permanent, out)
        self.djob = _Job(work)

        def done(res, err):
            self.bar.setVisible(False)
            if err:
                QMessageBox.warning(self, "Delete", err)
            elif res:
                msg = (f"Deleted {res['deleted']} item(s), freed {storage.human(res['freed'])}"
                       + (" (in the Trash until you empty it)" if res.get("trashed") else "") + ".")
                if res["failed"]:
                    msg += "\nNot deleted: " + "; ".join(f"{n} — {r}" for n, r in res["failed"][:6])
                self.log.emit(msg.splitlines()[0])
                QMessageBox.information(self, "Delete", msg)
            self._checked.clear()
            self.refresh()
        qt_workers.connect_main(self.djob.done, done)
        self.dthread = qt_workers.start(self.djob, self.djob.run, [self.djob.done])
