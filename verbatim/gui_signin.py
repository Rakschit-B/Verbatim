# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""The sign-in screen (3.12): Infinite Story team only."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import qt_workers


class _Waiter(QObject):
    done = Signal(str, str)

    def __init__(self, si):
        super().__init__()
        self.si = si

    def run(self):
        try:
            self.done.emit(self.si.finish(), "")
        except Exception as exc:  # noqa: BLE001
            self.done.emit("", str(exc))


class SignInDialog(QDialog):
    """Modal. exec() == Accepted only for an allowed Infinite Story account."""

    def __init__(self, parent=None, reason: str = ""):
        super().__init__(parent)
        try:                                              # the app's own look (dark studio theme)
            from . import ui_theme as th
            from .platform_info import user_data_dir

            t = th.tokens(th.DARK, 0)
            self.setStyleSheet(th.stylesheet(t, th.write_qss_images(user_data_dir() / "ui", t)))
        except Exception:  # noqa: BLE001
            pass
        self.setWindowTitle("VERBATIM — Infinite Story sign-in")
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(10)
        t = QLabel("Sign in to VERBATIM")
        t.setStyleSheet("font-size:22px;font-weight:800;")
        v.addWidget(t)
        sub = QLabel((reason + "\n\n" if reason else "") +
                     "VERBATIM is an internal Infinite Story tool. Sign in with your Infinite Story Microsoft "
                     "account (name@infinitestory.in). Microsoft checks your password and your usual second step "
                     "— Authenticator, SMS or email code.")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.code = QLabel("")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.code.setStyleSheet("font-size:30px;font-weight:800;letter-spacing:4px;padding:10px;")
        v.addWidget(self.code)
        self.how = QLabel("")
        self.how.setWordWrap(True)
        self.how.setAlignment(Qt.AlignCenter)
        v.addWidget(self.how)
        row = QHBoxLayout()
        self.go = QPushButton("Sign in with Microsoft")
        self.go.setObjectName("primary")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        row.addWidget(self.go)
        self.copy = QPushButton("Copy code")
        self.copy.setVisible(False)
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.code.text()))
        row.addWidget(self.copy)
        quit_ = QPushButton("Quit")
        quit_.clicked.connect(self.reject)
        row.addWidget(quit_)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.email = ""

    def start(self):
        from . import access

        self.go.setEnabled(False)
        self.status.setText("Contacting Microsoft…")
        try:
            self.si = access.SignIn()
            flow = self.si.start()
        except Exception as exc:  # noqa: BLE001
            self.go.setEnabled(True)
            self.status.setText(f"Could not start sign-in: {exc}")
            return
        self.code.setText(flow["user_code"])
        self.copy.setVisible(True)
        url = flow.get("verification_uri", "https://microsoft.com/devicelogin")
        self.how.setText(f"Your browser opens <b>{url}</b> — enter this code there and sign in.")
        self.how.setTextFormat(Qt.RichText)
        self.status.setText("Waiting for you to finish signing in…")
        QDesktopServices.openUrl(QUrl(url))
        self.w = _Waiter(self.si)
        qt_workers.connect_main(self.w.done, self._done)
        self.t = qt_workers.start(self.w, self.w.run, [self.w.done])

    def _done(self, email: str, err: str):
        if email:
            self.email = email
            self.accept()
            return
        self.go.setEnabled(True)
        self.go.setText("Try again")
        self.code.setText("")
        self.copy.setVisible(False)
        self.status.setText(err.split(": ", 1)[-1] if err else "Sign-in did not finish.")


def gate(parent=None, reason: str = "") -> bool:
    """True when the user may use VERBATIM (already signed in, exempt, or signs in now)."""
    from . import access

    if not access.needs_sign_in():
        return True
    return SignInDialog(parent, reason).exec() == QDialog.Accepted
