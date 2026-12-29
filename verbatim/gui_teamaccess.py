# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Team access — admin screen (3.12). Only on the computer that holds the admin key (Rakschit's).

* Requests: who asked, their computer, when and from where → Approve / Deny.
* People & computers: everyone approved, version, last seen, last location, recent check-ins → Revoke.
* Approve a code: the copy-paste route for people without the relay.
* Admin key: set up once, export a backup, import on a replacement computer.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import qt_workers


class _Call(QObject):
    done = Signal(object, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(), "")
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, str(exc))


def _when(iso: str) -> str:
    return (iso or "").replace("T", " ")[:16]


class TeamAccessDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from . import teamaccess

        self.ta = teamaccess
        self.setWindowTitle("Team access")
        self.resize(980, 600)
        v = QVBoxLayout(self)
        self.head = QLabel("")
        self.head.setWordWrap(True)
        v.addWidget(self.head)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        # requests
        rq = QWidget()
        rl = QVBoxLayout(rq)
        self.req = self._table(["Name", "Email", "Computer", "System", "From", "Asked", "State"])
        rl.addWidget(self.req, 1)
        rb = QHBoxLayout()
        for text, fn in (("Approve", self.approve), ("Deny", self.deny), ("Refresh", self.refresh)):
            b = QPushButton(text)
            if text == "Approve":
                b.setObjectName("primary")
            b.clicked.connect(fn)
            rb.addWidget(b)
        rb.addStretch()
        rl.addLayout(rb)
        self.tabs.addTab(rq, "Requests")
        # devices
        dv = QWidget()
        dl = QVBoxLayout(dv)
        self.dev = self._table(["Name", "Email", "Computer", "System", "VERBATIM", "Last seen", "Last location",
                                "State"])
        self.dev.itemSelectionChanged.connect(self._history)
        dl.addWidget(self.dev, 1)
        self.hist = QLabel("")
        self.hist.setWordWrap(True)
        dl.addWidget(self.hist)
        db = QHBoxLayout()
        rv = QPushButton("Revoke access")
        rv.setObjectName("danger")
        rv.clicked.connect(self.revoke)
        db.addWidget(rv)
        db.addStretch()
        dl.addLayout(db)
        self.tabs.addTab(dv, "People & computers")
        # codes
        cd = QWidget()
        cl = QVBoxLayout(cd)
        cl.addWidget(QLabel("Paste a request code someone sent you:"))
        self.code_in = QPlainTextEdit()
        self.code_in.setFixedHeight(70)
        cl.addWidget(self.code_in)
        cb = QPushButton("Check and approve")
        cb.setObjectName("primary")
        cb.clicked.connect(self.approve_code)
        cl.addWidget(cb, 0, Qt.AlignLeft)
        cl.addWidget(QLabel("Approval code to send back:"))
        self.code_out = QPlainTextEdit()
        self.code_out.setReadOnly(True)
        self.code_out.setFixedHeight(70)
        cl.addWidget(self.code_out)
        cl.addStretch()
        self.tabs.addTab(cd, "Approve a code")
        # admin key
        ak = QWidget()
        al = QVBoxLayout(ak)
        self.key_lab = QLabel("")
        self.key_lab.setWordWrap(True)
        self.key_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        al.addWidget(self.key_lab)
        kb = QHBoxLayout()
        for text, fn in (("Set up this computer as admin", self.setup_key), ("Copy public key", self.copy_pub),
                         ("Export backup…", self.export_key), ("Import admin key…", self.import_key)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            kb.addWidget(b)
        kb.addStretch()
        al.addLayout(kb)
        al.addStretch()
        self.tabs.addTab(ak, "Admin key")
        self.status = QLabel("")
        v.addWidget(self.status)
        self.data = {"requests": [], "devices": []}
        self._render_key()
        if self.ta.is_admin():
            self.refresh()
        else:
            self.tabs.setCurrentIndex(3)

    def _table(self, cols):
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        t.setSelectionBehavior(QTableWidget.SelectRows)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        return t

    def _bg(self, fn, then):
        job = _Call(fn)
        qt_workers.connect_main(job.done, then)
        self._jobs = getattr(self, "_jobs", []) + [(job, qt_workers.start(job, job.run, [job.done]))]

    # ---------------------------------------------------------------- data
    def refresh(self):
        cfg = self.ta.config()
        if not cfg.get("relay"):
            self.head.setText("No access relay is set up in this build — approve people with codes "
                              "(Approve a code tab).")
            return
        self.status.setText("Loading…")

        def then(res, err):
            if err:
                self.status.setText(err)
                return
            self.data = res or {"requests": [], "devices": []}
            self._fill()
        self._bg(self.ta.admin_overview, then)

    def _fill(self):
        rq = sorted(self.data.get("requests", []), key=lambda r: r.get("requested_at", ""), reverse=True)
        self.req.setRowCount(len(rq))
        for i, r in enumerate(rq):
            for j, val in enumerate([r.get("name", ""), r.get("email", ""), r.get("device_name", ""), r.get("os", ""),
                                     self.ta.where(r), _when(r.get("requested_at", "")), r.get("state", "")]):
                self.req.setItem(i, j, QTableWidgetItem(val))
        dv = sorted(self.data.get("devices", []), key=lambda r: r.get("last_seen", ""), reverse=True)
        self.dev.setRowCount(len(dv))
        for i, r in enumerate(dv):
            loc = self.ta.where({"location": r.get("last_location") or r.get("location")})
            for j, val in enumerate([r.get("name", ""), r.get("email", ""), r.get("device_name", ""), r.get("os", ""),
                                     r.get("app_version", ""), _when(r.get("last_seen", "")), loc,
                                     r.get("state", "")]):
                self.dev.setItem(i, j, QTableWidgetItem(val))
        self._rq, self._dv = rq, dv
        pend = sum(1 for r in rq if r.get("state") == "pending")
        self.head.setText(f"{pend} waiting for approval · {sum(1 for d in dv if d.get('state') == 'approved')} "
                          f"people/computers with access. Locations are approximate (from the internet "
                          f"connection), not GPS.")
        self.status.setText("")
        if pend:
            self.tabs.setCurrentIndex(0)

    def _history(self):
        r = self.dev.currentRow()
        if r < 0 or r >= len(getattr(self, "_dv", [])):
            return
        h = self._dv[r].get("history", [])[:8]
        self.hist.setText("Recent check-ins: " + "; ".join(
            f"{_when(x.get('at', ''))} — {', '.join(p for p in (x.get('city'), x.get('country')) if p) or '?'}"
            for x in h) if h else "No check-ins yet.")

    # ---------------------------------------------------------------- decisions
    def _sel(self, table, rows):
        r = table.currentRow()
        return rows[r] if 0 <= r < len(rows) else None

    def approve(self):
        r = self._sel(self.req, getattr(self, "_rq", []))
        if not r:
            return
        if QMessageBox.question(self, "Approve", f"Give {r.get('name')} ({r.get('email')}) access on "
                                f"“{r.get('device_name')}” — {self.ta.where(r)}?") != QMessageBox.Yes:
            return
        self._bg(lambda: self.ta.approve(r), lambda _g, err: (self.status.setText(err or "Approved — their "
                                                                                    "VERBATIM opens in a few "
                                                                                    "seconds."), self.refresh()))

    def deny(self):
        r = self._sel(self.req, getattr(self, "_rq", []))
        if r:
            self._bg(lambda: self.ta.deny(r["device_id"]), lambda _x, err: (self.status.setText(err or "Denied."),
                                                                           self.refresh()))

    def revoke(self):
        r = self._sel(self.dev, getattr(self, "_dv", []))
        if not r:
            return
        if QMessageBox.question(self, "Revoke", f"Remove access for {r.get('email')} on "
                                f"“{r.get('device_name')}”? It locks at its next check-in (start, or within 6 "
                                "hours).") != QMessageBox.Yes:
            return
        self._bg(lambda: self.ta.revoke(r["device_id"]), lambda _x, err: (self.status.setText(err or "Revoked."),
                                                                          self.refresh()))

    def approve_code(self):
        try:
            req = self.ta.read_request_code(self.code_in.toPlainText())
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        if QMessageBox.question(self, "Approve", f"Approve {req.get('name')} ({req['email']}) on "
                                f"“{req.get('device_name')}” ({req.get('os')})?") != QMessageBox.Yes:
            return
        try:
            g = self.ta.approve(req)
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        self.code_out.setPlainText(g)
        QGuiApplication.clipboard().setText(g)
        self.status.setText("Approval code copied — send it back to them.")

    # ---------------------------------------------------------------- admin key
    def _render_key(self):
        pub = self.ta.admin_pub()
        if not pub:
            self.key_lab.setText("This computer is not the admin yet. Press “Set up this computer as admin” once, "
                                 "on Rakschit's computer only.")
        elif self.ta.is_admin():
            self.key_lab.setText(f"This computer is the VERBATIM admin.\nPublic key: {pub}\n\nExport a backup and "
                                 "keep it somewhere safe (a password manager) — without it, nobody can approve "
                                 "new people if this computer is lost.")
        else:
            self.key_lab.setText(f"Admin key created: {pub}\n\nIt is not in this build yet — send this public key "
                                 "so the next build (and the access relay) trust it.")

    def setup_key(self):
        if self.ta.admin_pub() and QMessageBox.question(
                self, "Admin key", "This computer already has an admin key. Keep it?") == QMessageBox.Yes:
            return
        pub = self.ta.create_admin_key()
        QGuiApplication.clipboard().setText(pub)
        self._render_key()
        self.status.setText("Admin key created; public key copied.")

    def copy_pub(self):
        QGuiApplication.clipboard().setText(self.ta.admin_pub())
        self.status.setText("Public key copied.")

    def export_key(self):
        try:
            k = self.ta.export_admin_key()
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        if QMessageBox.warning(self, "Export admin key", "Anyone with this key can let people into VERBATIM. "
                               "Copy it into a password manager only.", QMessageBox.Ok | QMessageBox.Cancel) \
                != QMessageBox.Ok:
            return
        QGuiApplication.clipboard().setText(k)
        self.status.setText("Admin key copied — paste it into your password manager, then copy something else.")

    def import_key(self):
        text, ok = QInputDialog.getText(self, "Import admin key", "Paste the admin key (VBADMIN1.…):")
        if not ok or not text.strip():
            return
        try:
            self.ta.import_admin_key(text)
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        self._render_key()
        self.refresh()


def pending_count() -> int:
    """For the admin's notification: how many people are waiting."""
    from . import teamaccess

    if not teamaccess.is_admin() or not teamaccess.config().get("relay"):
        return 0
    try:
        return sum(1 for r in teamaccess.admin_overview().get("requests", []) if r.get("state") == "pending")
    except Exception:  # noqa: BLE001
        return 0


_ = QWidget
