# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Extract Audio page (3.8 add-on): a video in → full sound track, dialogue, music, effects, vocals, instrumental.

Every stem plays in the player bar and downloads as MP3 or WAV; dialogue can go straight to Transcribe, and any
stem can become a lane in the Voiceover mixer or a reference in the Learning library.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import qt_workers
from . import ui_theme as th
from .gui_player import Cover, Media, fmt, save_copy
from .gui_voiceover import _card, _Job, _label, _t

VIDEO_AUDIO = "Video or audio (*.mp4 *.mov *.mkv *.m4v *.avi *.webm *.mxf *.mts *.mp3 *.wav *.m4a *.aac *.flac)"
GLYPH = {"full": "wave", "dialogue": "quotes", "music": "music", "effects": "sparkle", "vocals": "mic_on",
         "instrumental": "piano"}


class StemRow(QFrame):
    """One extracted lane: play · ⬇ MP3 · ⬇ WAV · more (transcribe, use in voiceover, teach)."""

    def __init__(self, page, key: str, files: dict, seconds: float, seed: int):
        super().__init__()
        from .soundtrack import LABELS

        self.page, self.key, self.files = page, key, files
        self.setObjectName("card2")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)
        cov = Cover(40)
        cov.set(GLYPH.get(key, "wave"), seed)
        h.addWidget(cov)
        info = QVBoxLayout()
        info.setSpacing(1)
        self.title = LABELS.get(key, key.title())
        info.addWidget(_label(self.title, "tileTitle"))
        info.addWidget(_label(fmt(int(seconds * 1000)), "hint"))
        h.addLayout(info, 1)
        play = QPushButton()
        play.setObjectName("playBtn")
        play.setIcon(th.icon("play", _t()["bg"], 16, weight="fill"))
        play.setToolTip("Play in the player bar")
        play.clicked.connect(self.play)
        h.addWidget(play)
        for kind in ("mp3", "wav"):
            b = QPushButton(f"⬇  {kind.upper()}")
            b.setObjectName("dl")
            b.setEnabled(bool(files.get(kind)) and Path(files.get(kind, "")).exists())
            b.clicked.connect(lambda _=False, k=kind: save_copy(self, self.files[k]))
            h.addWidget(b)
        more = QPushButton()
        more.setObjectName("iconBtn")
        more.setIcon(th.icon("more", _t()["sub"], 18))
        menu = QMenu(more)
        if key in ("dialogue", "full", "vocals"):
            menu.addAction("Transcribe this", lambda: page.transcribe(self.main()))
        menu.addAction("Use as a lane in Voiceover", lambda: page.to_voiceover(self.key, self.main()))
        menu.addAction("Teach VERBATIM with this (Learning library)", lambda: page.to_learning(self.key, self.main()))
        menu.addSeparator()
        menu.addAction("Show in folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.main()).parent))))
        more.clicked.connect(lambda: menu.exec(more.mapToGlobal(more.rect().bottomLeft())))
        h.addWidget(more)

    def main(self) -> str:
        return self.files.get("wav") or self.files.get("mp3") or ""

    def play(self):
        Media.get().load(self.main(), self.title, Path(self.page.source or self.main()).stem,
                         queue=self.page.queue())


class ExtractAudio(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.thread = None
        self.source = ""
        self.rows: list[StemRow] = []
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        h.addWidget(self._left(), 1)
        h.addWidget(self._right(), 1)
        self.setAcceptDrops(True)

    # ------------------------------------------------------------ left: source + choices
    def _left(self):
        c = _card()
        v = QVBoxLayout(c)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        v.addWidget(_label("1 · THE VIDEO", "kicker"))
        self.drop = QPushButton("   Drop a video here, or click to choose")
        self.drop.setObjectName("dropZone")
        self.drop.setIcon(th.icon("video", _t()["sub"], 22))
        self.drop.setMinimumHeight(96)
        self.drop.setCursor(Qt.PointingHandCursor)
        self.drop.clicked.connect(self.choose)
        v.addWidget(self.drop)
        self.info = _label("", "hint", wrap=True)
        v.addWidget(self.info)
        srow = QHBoxLayout()
        self.sec_btn = QPushButton("  Select a section…")
        self.sec_btn.setObjectName("ghost")
        self.sec_btn.setIcon(th.icon("scissors", _t()["ink"], 15))
        self.sec_btn.setToolTip("Choose part of the file on its waveform — extract or export only that part")
        self.sec_btn.setEnabled(False)
        self.sec_btn.clicked.connect(self.pick_section)
        srow.addWidget(self.sec_btn)
        self.sec_lab = _label("Whole file", "hint")
        srow.addWidget(self.sec_lab, 1)
        v.addLayout(srow)
        v.addWidget(_label("2 · WHAT TO PULL OUT", "kicker"))
        self.c_full = QCheckBox("Full sound track — exactly as it is (WAV + MP3)")
        self.c_full.setChecked(True)
        self.c_dme = QCheckBox("Dialogue / voice-over, music and sound effects — three separate lanes")
        self.c_dme.setChecked(True)
        self.c_songs = QCheckBox("Vocals and instrumental — best for songs and music videos")
        self.c_best = QCheckBox("    Best-quality vocals — Mel-Band RoFormer (slower, cleaner)")
        self.c_best.setToolTip("A newer, much cleaner vocal model (MIT). Downloads once; about 2–3 min per song "
                               "minute on a laptop CPU.")
        self.c_stems4 = QCheckBox("Four stems — drums, bass, other instruments, vocals (SCNet)")
        self.c_stereo = QCheckBox("Keep the stems in stereo (twice as long)")
        for b in (self.c_full, self.c_dme, self.c_songs, self.c_best, self.c_stems4, self.c_stereo):
            b.toggled.connect(self.estimate)
            v.addWidget(b)
        about = _label("Dialogue / music / effects uses TIGER-DnR, trained on film and TV sound tracks. It runs on "
                       "your computer; the 7 MB model downloads once.", "hint", wrap=True)
        v.addWidget(about)
        v.addStretch()
        self.est = _label("", "hint")
        v.addWidget(self.est)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        v.addWidget(self.status)
        self.go = QPushButton("   Extract audio")
        self.go.setObjectName("start")
        self.go.setIcon(th.icon("scissors", "#FFFFFF", 20, weight="fill"))
        self.go.setCursor(Qt.PointingHandCursor)
        self.go.setEnabled(False)
        self.go.clicked.connect(self.run)
        v.addWidget(self.go)
        return c

    # ------------------------------------------------------------ right: results + history
    def _right(self):
        c = _card()
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 18, 18, 18)
        v.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_label("Lanes", "h2"))
        head.addStretch()
        self.all_btn = QPushButton("⬇  Download all")
        self.all_btn.setObjectName("dl")
        self.all_btn.setEnabled(False)
        self.all_btn.clicked.connect(self.save_all)
        head.addWidget(self.all_btn)
        v.addLayout(head)
        self.results = QVBoxLayout()
        self.results.setSpacing(8)
        v.addLayout(self.results)
        self.empty = _label("Your extracted lanes appear here — play any of them, or download MP3 / WAV.", "hint",
                            wrap=True)
        self.results.addWidget(self.empty)
        v.addSpacing(8)
        v.addWidget(_label("EARLIER", "kicker"))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.hist = QVBoxLayout(inner)
        self.hist.setContentsMargins(0, 0, 0, 0)
        self.hist.setSpacing(4)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        return c

    # ------------------------------------------------------------ source
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.set_source(urls[0])

    def choose(self):
        p, _ = QFileDialog.getOpenFileName(self, "Video to extract audio from", str(Path.home()), VIDEO_AUDIO)
        if p:
            self.set_source(p)

    def pick_section(self):
        from .gui_clip import ClipEditor

        dlg = ClipEditor(self, self.source, "Extract only this section")
        if dlg.exec() and dlg.section:
            a, b = dlg.section
            full = abs(a) < 0.05 and abs(b - getattr(self, "secs", b)) < 0.05
            self.section = None if full else (a, b)
            self.sec_lab.setText("Whole file" if full else f"Only {fmt(int(a * 1000))} – {fmt(int(b * 1000))}")

    def set_source(self, path: str):
        self.section = None
        if hasattr(self, "sec_lab"):
            self.sec_lab.setText("Whole file")
        from .audio import probe
        from .soundtrack import NO_SOUND, audio_streams

        self.source = path
        self.drop.setText("   " + Path(path).name)
        streams = audio_streams(path)
        self.secs = 0.0
        if not streams:
            self.info.setText("⚠  " + NO_SOUND)
            self.go.setEnabled(False)
            self.est.setText("")
            return
        try:
            self.secs = probe(path).duration
        except Exception:
            self.secs = 0.0
        extra = f" · {len(streams)} audio tracks (the first is used)" if len(streams) > 1 else ""
        self.info.setText(f"{fmt(int(self.secs * 1000))} long{extra}")
        self.go.setEnabled(True)
        self.sec_btn.setEnabled(True)
        self.estimate()

    def estimate(self):
        from .soundtrack import estimate_minutes

        if not self.source or not getattr(self, "secs", 0):
            return
        m = estimate_minutes(self.secs, self.parts(), self.c_stereo.isChecked())
        self.est.setText(f"About {m:.0f} min on this computer" if m >= 1.5 else "Under two minutes")
        self.c_stereo.setEnabled(self.c_dme.isChecked())

    def parts(self) -> tuple:
        return tuple(k for k, b in (("full", self.c_full), ("dme", self.c_dme), ("songs", self.c_songs),
                                    ("stems4", self.c_stems4))
                     if b.isChecked())

    # ------------------------------------------------------------ run
    def run(self):
        if self.thread and self.thread.isRunning():
            return
        parts = self.parts()
        if not parts:
            QMessageBox.information(self, "Extract audio", "Tick at least one thing to pull out.")
            return
        from .gui_shell import track
        from .soundtrack import extract

        src, out, stereo = self.source, self.w.s.output_dir, self.c_stereo.isChecked()
        best, section = self.c_best.isChecked(), getattr(self, "section", None)
        self.go.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self.worker = _Job(lambda p: extract(src, out, parts, stereo, p, best_vocals=best, section=section))
        qt_workers.connect_main(self.worker.progress, self.on_progress)
        qt_workers.connect_main(self.worker.done, self.on_done)
        track(self.w, self.worker, f"Extract audio: {Path(src).name}", "download")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])

    def on_progress(self, f, m):
        self.bar.setValue(int(1000 * max(0.0, min(1.0, f))))
        self.status.setText(m)

    def on_done(self, res, err):
        self.go.setEnabled(True)
        self.bar.setVisible(False)
        if err:
            self.status.setText("Could not extract — " + err)
            QMessageBox.warning(self, "Extract audio", err)
            return
        self.status.setText("Done — every lane is below. Saved in " + res["folder"])
        self.show_result(res)
        self.fill_history()
        self.log.emit(f"Extracted audio: {res['folder']}")

    def show_result(self, res: dict):
        while self.results.count():
            it = self.results.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.rows = []
        self.last = res
        for i, (k, files) in enumerate(res.get("files", {}).items()):
            row = StemRow(self, k, files, float(res.get("seconds") or 0), i)
            self.rows.append(row)
            self.results.addWidget(row)
        self.all_btn.setEnabled(bool(self.rows))
        if not self.rows:
            self.results.addWidget(_label("Nothing was extracted.", "hint"))

    def queue(self):
        return [(r.main(), r.title, Path(self.source or r.main()).stem) for r in self.rows]

    def save_all(self):
        import shutil

        d = QFileDialog.getExistingDirectory(self, "Save every lane to…", str(Path.home() / "Downloads"))
        if not d:
            return
        n = 0
        for r in self.rows:
            for f in r.files.values():
                if f and Path(f).exists():
                    shutil.copy2(f, Path(d) / Path(f).name)
                    n += 1
        self.status.setText(f"Saved {n} files to {d}")

    def fill_history(self):
        from .soundtrack import history

        while self.hist.count():
            it = self.hist.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        items = history(self.w.s.output_dir)[:12]
        for rec in items:
            b = QPushButton(f"{Path(rec.get('media', '')).name}  ·  {len(rec.get('files', {}))} lanes")
            b.setObjectName("listRow")
            b.clicked.connect(lambda _=False, r=rec: (setattr(self, "source", r.get("media", "")),
                                                      self.show_result(r)))
            self.hist.addWidget(b)
        if not items:
            self.hist.addWidget(_label("Nothing extracted yet.", "hint"))
        self.hist.addStretch()

    def refresh(self):
        self.fill_history()

    # ------------------------------------------------------------ hand-offs
    def transcribe(self, path: str):
        self.w.add_paths([path])
        self.w.go("transcribe")

    def to_voiceover(self, key: str, path: str):
        lane = {"dialogue": "voice", "vocals": "voice", "music": "music", "instrumental": "music",
                "effects": "sfx"}.get(key, "music")
        self.w.go("voiceover")
        self.w.vo.set_lane_file(lane, path)

    def to_learning(self, key: str, path: str):
        kind = {"dialogue": "voiceover", "vocals": "singing", "music": "music", "instrumental": "music",
                "full": "song", "effects": "sfx"}.get(key, "music")
        self.w.go("learn")
        self.w.learn.add_files([path], kind)
