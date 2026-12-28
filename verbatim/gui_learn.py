# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Learning library page (3.8): upload recordings, songs, music and singing styles, lyrics and SFX to teach VERBATIM."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import qt_workers
from . import ui_theme as th
from .gui_player import Cover, Media
from .gui_voiceover import _card, _Job, _label, _t

GLYPH = {"voiceover": "mic_on", "song": "vinyl", "music": "music", "singing": "voice", "lyrics": "pen",
         "sfx": "sparkle", "recording": "record"}


class KindTile(QFrame):
    def __init__(self, page, kind: str, title: str, about: str, i: int):
        super().__init__()
        self.setObjectName("card2")
        self.setAcceptDrops(True)
        self.page, self.kind = page, kind
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        top = QHBoxLayout()
        c = Cover(36)
        c.set(GLYPH.get(kind, "plus"), i)
        top.addWidget(c)
        top.addWidget(_label(title, "tileTitle"), 1)
        self.count = _label("", "pill")
        top.addWidget(self.count)
        v.addLayout(top)
        v.addWidget(_label(about, "hint", wrap=True))
        b = QPushButton("  Upload…")
        b.setObjectName("ghost")
        b.setIcon(th.icon("upload", _t()["ink"], 15))
        b.clicked.connect(lambda: page.upload(kind))
        v.addWidget(b)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.page.add_files(paths, self.kind)


class LearningPage(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.thread = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        left = _card()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(18, 18, 18, 18)
        lv.setSpacing(12)
        lv.addWidget(_label("Teach VERBATIM", "h2"))
        lv.addWidget(_label("Upload what you love. VERBATIM keeps a copy on this computer, studies it, and uses it: "
                            "voiceover styles, the sound and singing of your songs, your lyric voice, your effects. "
                            "Drop files on a tile, or press Upload.", "hint", wrap=True))
        from .learning import KINDS

        g = QGridLayout()
        g.setSpacing(10)
        self.tiles = {}
        for i, (k, (title, about)) in enumerate(KINDS.items()):
            t = KindTile(self, k, title, about, i)
            self.tiles[k] = t
            g.addWidget(t, i // 2, i % 2)
        lv.addLayout(g)
        lv.addStretch()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        lv.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        lv.addWidget(self.status)
        h.addWidget(left, 3)
        right = _card()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(18, 18, 18, 18)
        rv.setSpacing(8)
        rv.addWidget(_label("What VERBATIM has learned", "h2"))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.list = QVBoxLayout(inner)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(6)
        sc.setWidget(inner)
        rv.addWidget(sc, 1)
        rv.addWidget(_label("TEAM LEARNING", "kicker"))
        trow = QHBoxLayout()
        share = QPushButton("  Share my learning…")
        share.setObjectName("ghost")
        share.setIcon(th.icon("upload", _t()["ink"], 15))
        share.setToolTip("Save everything VERBATIM learned on this computer as a pack for the team folder / the admin")
        share.clicked.connect(self.share)
        trow.addWidget(share)
        self.admin_btn = QPushButton("  Admin…")
        self.admin_btn.setObjectName("ghost")
        self.admin_btn.setIcon(th.icon("lock", _t()["ink"], 15))
        self.admin_btn.setToolTip("Admin only: sign in with Microsoft to collect and download the team's learning")
        self.admin_btn.clicked.connect(self.admin)
        trow.addWidget(self.admin_btn)
        trow.addStretch()
        rv.addLayout(trow)
        h.addWidget(right, 2)

    def refresh(self):
        from .learning import KINDS, items

        allit = items()
        for k, t in self.tiles.items():
            n = sum(1 for d in allit if d["kind"] == k)
            t.count.setText(str(n) if n else "")
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        for d in allit[:200]:
            row = QFrame()
            row.setObjectName("card2")
            hl = QHBoxLayout(row)
            hl.setContentsMargins(10, 8, 10, 8)
            info = QVBoxLayout()
            info.setSpacing(1)
            info.addWidget(_label(f"{d['name']}", "tileTitle"))
            info.addWidget(_label(f"{KINDS[d['kind']][0]} · {d.get('summary', '')}", "hint", wrap=True))
            hl.addLayout(info, 1)
            if d["kind"] != "lyrics":
                p = QPushButton()
                p.setObjectName("iconBtn")
                p.setIcon(th.icon("play", _t()["sub"], 15, weight="fill"))
                p.clicked.connect(lambda _=False, d=d: Media.get().load(d["file"], d["name"], "Learning library"))
                hl.addWidget(p)
            if d["kind"] == "recording":
                vb = QPushButton("Voice Lab")
                vb.setObjectName("link")
                vb.clicked.connect(lambda: self.w.go("voice"))
                hl.addWidget(vb)
            x = QPushButton()
            x.setObjectName("iconBtn")
            x.setToolTip("Forget this (it stops influencing anything)")
            x.setIcon(th.icon("trash", _t()["sub"], 15))
            x.clicked.connect(lambda _=False, d=d: self.forget(d))
            hl.addWidget(x)
            self.list.addWidget(row)
        if not allit:
            self.list.addWidget(_label("Nothing yet — upload a few favourites on the left.", "hint", wrap=True))
        self.list.addStretch()

    def upload(self, kind: str):
        from .learning import KINDS

        filt = "Text (*.txt *.md *.lrc *.docx)" if kind == "lyrics" else \
            "Audio or video (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.aif *.aiff *.mp4 *.mov *.mkv *.webm)"
        paths, _ = QFileDialog.getOpenFileNames(self, KINDS[kind][0], str(Path.home()), filt)
        if paths:
            self.add_files(paths, kind)

    def add_files(self, paths: list[str], kind: str):
        if self.thread and self.thread.isRunning():
            QMessageBox.information(self, "Learning", "Still learning from the last files — one moment.")
            return
        notes = ""
        if kind in ("song", "music", "singing"):
            notes, ok = QInputDialog.getText(self, "Describe it (optional)",
                                             "Genre / mood words to remember with it — e.g. “sufi rock, live tabla, "
                                             "soaring male vocal”:")
            if not ok:
                return
        from .gui_shell import track
        from .learning import add

        out = self.w.s.output_dir
        self.bar.setVisible(True)

        def work(p):
            done, errs = [], []
            for i, f in enumerate(paths):
                try:
                    done.append(add(f, kind, notes, out, lambda x, m, i=i: p((i + x) / len(paths), m)))
                except Exception as exc:
                    errs.append(f"{Path(f).name}: {exc}")
            return {"done": done, "errors": errs}

        self.worker = _Job(work)
        qt_workers.connect_main(self.worker.progress, lambda f, m: (self.bar.setValue(int(1000 * f)),
                                                                     self.status.setText(m)))
        qt_workers.connect_main(self.worker.done, self.on_done)
        track(self.w, self.worker, f"Learning from {len(paths)} file(s)")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])

    def on_done(self, res, err):
        self.bar.setVisible(False)
        if err:
            QMessageBox.warning(self, "Learning", err)
            return
        n = len(res["done"])
        msg = f"Learned from {n} file(s)." if n else "Nothing was learned."
        if res["errors"]:
            msg += "  Skipped: " + "; ".join(res["errors"][:3])
        self.status.setText(msg)
        self.log.emit("Learning library: " + msg)
        self.refresh()

    def forget(self, d: dict):
        from .learning import remove

        if QMessageBox.question(self, "Forget", f"Forget “{d['name']}”? It stops influencing VERBATIM.") != \
                QMessageBox.Yes:
            return
        remove(d["id"], self.w.s.output_dir)
        self.refresh()


    # ------------------------------------------------------------------ 3.10 team learning
    def share(self):
        from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit

        from . import team

        dlg = QDialog(self)
        dlg.setWindowTitle("Share my learning")
        f = QFormLayout(dlg)
        f.addRow(_label("Saves what VERBATIM learned on this computer (Learning library, characters, voiceover "
                        "styles, pronunciations, music taste) as one pack. Put it in the team folder — the admin "
                        "combines everyone's packs.", "hint", wrap=True))
        name = QLineEdit()
        name.setPlaceholderText("Your name")
        f.addRow("Your name", name)
        voices = QCheckBox("Also include my cloned voices (only those with a consent record)")
        f.addRow(voices)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Choose folder and save")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted or not name.text().strip():
            return
        d = QFileDialog.getExistingDirectory(self, "Team folder (OneDrive / SharePoint / shared drive)",
                                             str(Path.home()))
        if not d:
            return
        try:
            p = team.export_pack(d, name.text().strip(), self.w.s.output_dir, voices.isChecked())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Share my learning", str(exc))
            return
        self.status.setText(f"Saved {p.name} — the admin can now collect it.")

    def admin(self):
        from . import team

        if not team.admin_email():
            if not self.sign_in():
                return
        AdminDialog(self).exec()

    def sign_in(self) -> bool:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QVBoxLayout

        from . import team

        cid = team.client_id()
        if not cid:
            cid, ok = QInputDialog.getText(
                self, "Admin sign-in — one-time setup",
                "Microsoft app (client) ID for VERBATIM admin sign-in.\n\nOne-time: portal.azure.com › Microsoft "
                "Entra ID › App registrations › New registration › name VERBATIM Admin, “Accounts in any "
                "organizational directory and personal Microsoft accounts”, then Authentication › Allow public "
                "client flows = Yes. Copy the Application (client) ID here:")
            if not ok or not cid.strip():
                return False
            team.set_client_id(cid.strip())
        try:
            si = team.AdminSignIn()
            flow = si.start()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Admin sign-in", str(exc))
            return False
        dlg = QDialog(self)
        dlg.setWindowTitle("Sign in with Microsoft")
        v = QVBoxLayout(dlg)
        v.addWidget(_label("1 · Open microsoft.com/devicelogin", "h3"))
        v.addWidget(_label("2 · Enter this code, sign in as rakschit@infinitestory.in or rakschit@gmail.com and "
                           "approve in Microsoft Authenticator:", "hint", wrap=True))
        code = _label(flow["user_code"], "display")
        code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(code)
        st = _label("Waiting for Microsoft…", "hint")
        v.addWidget(st)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        QDesktopServices.openUrl(QUrl(flow.get("verification_uri", "https://microsoft.com/devicelogin")))
        box = {}
        job = _Job(lambda p: si.finish())

        def done(email, err):
            box["email"], box["err"] = email, err
            if dlg.isVisible():
                dlg.accept() if email else dlg.reject()
        qt_workers.connect_main(job.done, done)
        th_ = qt_workers.start(job, job.run, [job.done])
        self._signin_thread = (job, th_)
        dlg.exec()
        if box.get("err"):
            QMessageBox.warning(self, "Admin sign-in", box["err"].split(": ", 1)[-1])
            return False
        if box.get("email"):
            self.status.setText(f"Signed in as admin: {box['email']}")
            return True
        return False


class AdminDialog:
    """Collect packs from the team folder, merge them, download the team learning, apply it here."""

    def __init__(self, page: LearningPage):
        from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout

        from . import team

        self.page = page
        self.dlg = QDialog(page)
        self.dlg.setWindowTitle(f"Team learning — admin ({team.admin_email()})")
        self.dlg.resize(640, 460)
        v = QVBoxLayout(self.dlg)
        v.addWidget(_label("Everyone's learning packs", "h2"))
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        v.addWidget(self.list, 1)
        self.QListWidgetItem = QListWidgetItem
        row = QHBoxLayout()
        for text, fn in (("Collect from team folder…", self.collect), ("Add packs…", self.add),
                         ("Download team learning…", self.download), ("Apply to this computer", self.apply_here),
                         ("Sign out", self.sign_out)):
            b = QPushButton(text)
            b.setObjectName("primary" if text.startswith("Download") else "ghost")
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.note = _label("Download team learning combines every pack in the list into one file. Send that file "
                           "with your next build request and every new VERBATIM starts with all of it.", "hint",
                           wrap=True)
        v.addWidget(self.note)
        self.packs: list[dict] = []

    def exec(self):
        return self.dlg.exec()

    def _show(self):
        self.list.clear()
        for m in self.packs:
            c = m.get("counts", {})
            self.list.addItem(f"{m.get('person', '?')}  ·  {m.get('made', '')}  ·  {c.get('learning', 0)} references, "
                              f"{c.get('styles', 0)} styles, {c.get('voices', 0)} voices")

    def collect(self):
        from . import team

        d = QFileDialog.getExistingDirectory(self.dlg, "Team folder", str(Path.home()))
        if d:
            have = {m["file"] for m in self.packs}
            self.packs += [m for m in team.collect(d) if m["file"] not in have]
            self._show()

    def add(self):
        from . import team

        paths, _ = QFileDialog.getOpenFileNames(self.dlg, "Learning packs", str(Path.home()),
                                                f"VERBATIM learning (*{team.EXT})")
        for p in paths:
            try:
                self.packs.append(team.read_manifest(p))
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self.dlg, "Pack", f"{Path(p).name}: {exc}")
        self._show()

    def _need_admin(self) -> bool:
        from . import team

        if not team.admin_email():
            QMessageBox.information(self.dlg, "Admin", "Your admin session ended — sign in again.")
            self.dlg.reject()
            return False
        return True

    def download(self):
        from . import team

        if not self._need_admin() or not self.packs:
            return
        dest, _ = QFileDialog.getSaveFileName(self.dlg, "Save team learning", str(Path.home() / "Downloads" /
                                              f"team{team.EXT}"), f"*{team.EXT}")
        if not dest:
            return
        p = team.merge([m["file"] for m in self.packs], dest, team.admin_email())
        m = team.read_manifest(p)
        self.note.setText(f"Team learning saved: {p.name} — {m['counts']['learning']} references, "
                          f"{m['counts']['characters']} characters, {m['counts']['styles']} styles from "
                          f"{len(self.packs)} packs.")

    def apply_here(self):
        from . import team

        if not self._need_admin() or not self.packs:
            return
        import tempfile

        tmp = Path(tempfile.mkdtemp()) / f"team{team.EXT}"
        team.merge([m["file"] for m in self.packs], tmp, team.admin_email())
        res = team.apply(tmp, self.page.w.s.output_dir)
        self.note.setText("Applied here: " + ", ".join(f"{v} {k}" for k, v in res.items()))
        self.page.refresh()

    def sign_out(self):
        from . import team

        team.sign_out()
        self.dlg.accept()
