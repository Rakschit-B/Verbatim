# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""The access screen (3.12): Infinite Story team only.

Main path: type your name and Infinite Story email → Request access → Rakschit approves on his computer →
VERBATIM unlocks by itself. Fallbacks: copy-paste codes (no relay / offline) and, when configured, Microsoft
sign-in."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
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


def _lab(text, style=""):
    w = QLabel(text)
    w.setWordWrap(True)
    if style:
        w.setStyleSheet(style)
    return w


class SignInDialog(QDialog):
    """Modal. exec() == Accepted only for an approved Infinite Story team member."""

    def __init__(self, parent=None, reason: str = ""):
        super().__init__(parent)
        try:                                              # the app's own look (dark studio theme)
            from . import ui_theme as th
            from .platform_info import user_data_dir

            t = th.tokens(th.DARK, 0)
            self.setStyleSheet(th.stylesheet(t, th.write_qss_images(user_data_dir() / "ui", t)))
        except Exception:  # noqa: BLE001
            pass
        from . import access, teamaccess

        self.cfg = teamaccess.config()
        self.ms = bool(access.config().get("client_id"))
        self.setWindowTitle("VERBATIM — Infinite Story team access")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(10)
        v.addWidget(_lab("Welcome to VERBATIM", "font-size:22px;font-weight:800;"))
        v.addWidget(_lab((reason + "\n\n" if reason else "") +
                         "VERBATIM is an internal Infinite Story tool. Ask for access with your Infinite Story "
                         "email — Rakschit approves it and VERBATIM opens by itself."))
        self.pages = QStackedWidget()
        v.addWidget(self.pages)
        # page 0 — request
        p0 = QWidget()
        f = QVBoxLayout(p0)
        f.setContentsMargins(0, 6, 0, 0)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Your name")
        self.email = QLineEdit()
        self.email.setPlaceholderText("name@infinitestory.in")
        st = teamaccess.state()
        self.name.setText(st.get("name", ""))
        self.email.setText(st.get("email", ""))
        f.addWidget(self.name)
        f.addWidget(self.email)
        f.addWidget(_lab("Shared with the Infinite Story admin: your name, email, this computer's name and "
                         "system, and the approximate location (city) of your internet connection — at the "
                         "request and each time VERBATIM starts.", "color:#9A9AAB;font-size:12px;"))
        row = QHBoxLayout()
        self.req = QPushButton("Request access")
        self.req.setObjectName("primary")
        self.req.setDefault(True)
        self.req.clicked.connect(self.request)
        row.addWidget(self.req)
        self.code_btn = QPushButton("Use codes instead")
        self.code_btn.setToolTip("No internet / the access service is not set up: send a request code to "
                                 "Rakschit and paste the approval code he sends back")
        self.code_btn.clicked.connect(lambda: self.pages.setCurrentIndex(2))
        row.addWidget(self.code_btn)
        if self.ms:
            msb = QPushButton("Sign in with Microsoft")
            msb.clicked.connect(self.microsoft)
            row.addWidget(msb)
        row.addStretch()
        f.addLayout(row)
        self.pages.addWidget(p0)
        # page 1 — waiting
        p1 = QWidget()
        w = QVBoxLayout(p1)
        self.wait = _lab("", "font-size:15px;")
        w.addWidget(self.wait)
        w.addWidget(_lab("You can leave this window open — VERBATIM opens as soon as you are approved.",
                         "color:#9A9AAB;"))
        back = QPushButton("Change details")
        back.clicked.connect(lambda: (self.timer.stop(), self.pages.setCurrentIndex(0)))
        w.addWidget(back, 0, Qt.AlignLeft)
        self.pages.addWidget(p1)
        # page 2 — codes
        p2 = QWidget()
        c = QVBoxLayout(p2)
        c.addWidget(_lab("1 · Fill in your name and email above, then copy your request code and send it to "
                         "Rakschit (WhatsApp, Teams or email)."))
        cr = QHBoxLayout()
        mk = QPushButton("Make my request code")
        mk.clicked.connect(self.make_code)
        cr.addWidget(mk)
        self.copy = QPushButton("Copy")
        self.copy.setEnabled(False)
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.mycode.toPlainText()))
        cr.addWidget(self.copy)
        cr.addStretch()
        c.addLayout(cr)
        self.mycode = QPlainTextEdit()
        self.mycode.setReadOnly(True)
        self.mycode.setFixedHeight(60)
        c.addWidget(self.mycode)
        c.addWidget(_lab("2 · Paste the approval code he sends back:"))
        self.grant = QPlainTextEdit()
        self.grant.setFixedHeight(60)
        c.addWidget(self.grant)
        gr = QHBoxLayout()
        ok = QPushButton("Unlock VERBATIM")
        ok.setObjectName("primary")
        ok.clicked.connect(self.use_grant)
        gr.addWidget(ok)
        b2 = QPushButton("Back")
        b2.clicked.connect(lambda: self.pages.setCurrentIndex(0))
        gr.addWidget(b2)
        gr.addStretch()
        c.addLayout(gr)
        self.pages.addWidget(p2)
        bottom = QHBoxLayout()
        self.status = _lab("")
        bottom.addWidget(self.status, 1)
        quit_ = QPushButton("Quit")
        quit_.clicked.connect(self.reject)
        bottom.addWidget(quit_)
        v.addLayout(bottom)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.check)
        if st.get("status") == "pending" and self.cfg.get("relay"):
            self._waiting()
        elif st.get("status") in ("revoked", "denied"):
            self.status.setText("Your access was " + st["status"] + ". You can ask again.")
        if not self.cfg.get("relay"):
            self.req.setEnabled(False)
            self.req.setToolTip("The access service is not set up in this build — use codes")

    # ---------------------------------------------------------------- relay
    def _bg(self, fn, then):
        job = _Call(fn)
        qt_workers.connect_main(job.done, then)
        self._jobs = getattr(self, "_jobs", []) + [(job, qt_workers.start(job, job.run, [job.done]))]

    def request(self):
        from . import teamaccess

        name, email = self.name.text().strip(), self.email.text().strip()
        self.req.setEnabled(False)
        self.status.setText("Sending your request…")

        def then(_res, err):
            self.req.setEnabled(True)
            if err:
                self.status.setText(err)
                return
            self._waiting()
        self._bg(lambda: teamaccess.request_access(email, name), then)

    def _waiting(self):
        from . import teamaccess

        st = teamaccess.state()
        self.wait.setText(f"Request sent for <b>{st.get('email', '')}</b>.<br>Waiting for Rakschit to approve…")
        self.wait.setTextFormat(Qt.RichText)
        self.pages.setCurrentIndex(1)
        self.status.setText("")
        self.timer.start()

    def check(self):
        from . import teamaccess

        def then(state, err):
            if err:
                self.status.setText("Can't reach the access service — still trying…")
                return
            if state == "approved" and teamaccess.valid():
                self.timer.stop()
                self.accept()
            elif state in ("denied", "revoked"):
                self.timer.stop()
                self.pages.setCurrentIndex(0)
                self.status.setText(f"The request was {state}. Check the email you entered, or ask Rakschit.")
        self._bg(teamaccess.poll, then)

    # ---------------------------------------------------------------- codes
    def make_code(self):
        from . import teamaccess

        try:
            code = teamaccess.request_code(self.email.text(), self.name.text())
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        self.mycode.setPlainText(code)
        self.copy.setEnabled(True)
        QGuiApplication.clipboard().setText(code)
        self.status.setText("Request code copied — send it to Rakschit.")

    def use_grant(self):
        from . import teamaccess

        try:
            teamaccess.accept_grant(self.grant.toPlainText())
        except Exception as exc:  # noqa: BLE001
            self.status.setText(str(exc))
            return
        self.accept()

    # ---------------------------------------------------------------- Microsoft (optional)
    def microsoft(self):
        from . import access

        try:
            self.si = access.SignIn()
            flow = self.si.start()
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"Microsoft sign-in is unavailable: {exc}")
            return
        url = flow.get("verification_uri", "https://microsoft.com/devicelogin")
        QGuiApplication.clipboard().setText(flow["user_code"])
        self.status.setText(f"Code {flow['user_code']} copied — enter it at {url} and sign in.")
        QDesktopServices.openUrl(QUrl(url))

        def then(email, err):
            if email:
                self.accept()
            else:
                self.status.setText(err.split(": ", 1)[-1] if err else "Sign-in did not finish.")
        self._bg(self.si.finish, then)


def gate(parent=None, reason: str = "") -> bool:
    """True when the user may use VERBATIM (already approved, exempt, or approved now)."""
    from . import access

    if not access.needs_sign_in():
        return True
    return SignInDialog(parent, reason).exec() == QDialog.Accepted
