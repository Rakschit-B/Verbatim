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
