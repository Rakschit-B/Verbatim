# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Video Maker page (3.12): topic or script → finished short video with voice, footage, music and subtitles."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLineEdit,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import qt_workers
from . import ui_theme as th
from .gui_voiceover import _card, _Job, _label, _t


class VideoMaker(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.thread = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        from PySide6.QtWidgets import QFrame, QScrollArea

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left = self._left()
        for cb in left.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        sc.setWidget(left)
        h.addWidget(sc, 3)
        right = self._right()
        right.setMaximumWidth(360)
        h.addWidget(right, 1)

    # ------------------------------------------------------------ left: what to make
    def _left(self):
        c = _card()
        v = QVBoxLayout(c)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(_label("1 · THE STORY", "kicker"))
        self.topic = QLineEdit()
        self.topic.setPlaceholderText("Topic — e.g. “Why clean energy matters to Delhi's families”")
        v.addWidget(self.topic)
        row = QHBoxLayout()
        self.lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko"):
            self.lang.addItem(LANG_NAMES.get(code, code), code)
        row.addWidget(self.lang)
        row.addWidget(_label("Length", "sub"))
        self.secs = QSpinBox()
        self.secs.setRange(10, 600)
        self.secs.setValue(45)
        self.secs.setSuffix(" s")
        row.addWidget(self.secs)
        self.writer = QComboBox()
        self.writer.addItem("Offline writer", "offline")
        self.writer.addItem("Claude writer", "claude")
        row.addWidget(self.writer)
        w = QPushButton("  Write the script")
        w.setObjectName("ghost")
        w.setIcon(th.icon("pen", _t()["ink"], 15))
        w.clicked.connect(self.write)
        row.addWidget(w)
        v.addLayout(row)
        self.tone = QLineEdit("engaging, clear, confident")
        self.tone.setPlaceholderText("Tone")
        v.addWidget(self.tone)
        self.script = QPlainTextEdit()
        self.script.setPlaceholderText("…or paste / edit your own script here. Paragraphs (blank line between) become "
                                       "scenes; each spoken line gets its own shots.")
        self.script.setMinimumHeight(170)
        v.addWidget(self.script, 1)
        v.addWidget(_label("2 · PICTURE", "kicker"))
        f = QFormLayout()
        self.aspect = QComboBox()
        for a, n in (("9:16", "9:16 — Reels, Shorts, Stories"), ("16:9", "16:9 — YouTube, presentations"),
                     ("1:1", "1:1 — square feed"), ("4:5", "4:5 — Instagram feed")):
            self.aspect.addItem(n, a)
        f.addRow("Format", self.aspect)
        src = QHBoxLayout()
        self.use_local = QCheckBox("Our footage")
        self.use_local.setChecked(True)
        src.addWidget(self.use_local)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Folder of our videos / photos (brand assets, shoots)")
        src.addWidget(self.folder, 1)
        pick = QPushButton("Choose…")
        pick.clicked.connect(self.choose_folder)
        src.addWidget(pick)
        f.addRow("Footage", src)
        st = QHBoxLayout()
        self.use_pexels = QCheckBox("Pexels stock")
        self.use_pixabay = QCheckBox("Pixabay stock")
        from . import videomaker

        self.use_pexels.setChecked(bool(videomaker.get_key("pexels")))
        self.use_pixabay.setChecked(bool(videomaker.get_key("pixabay")))
        st.addWidget(self.use_pexels)
        st.addWidget(self.use_pixabay)
        keys = QPushButton("Stock keys…")
        keys.setObjectName("link")
        keys.setToolTip("Free API keys from pexels.com/api and pixabay.com/api/docs — saved in the system keychain")
        keys.clicked.connect(self.keys)
        st.addWidget(keys)
        st.addStretch()
        f.addRow("", st)
        cr = QHBoxLayout()
        self.clip = QDoubleSpinBox()
        self.clip.setRange(1.5, 12)
        self.clip.setValue(4.0)
        self.clip.setSuffix(" s per shot (max)")
        cr.addWidget(self.clip)
        self.fit = QComboBox()
        self.fit.addItem("Fill the frame (crop)", "crop")
        self.fit.addItem("Show whole shot (letterbox)", "letterbox")
        cr.addWidget(self.fit)
        self.trans = QComboBox()
        self.trans.addItem("Straight cuts", "cut")
        self.trans.addItem("Dip between shots", "dip")
        cr.addWidget(self.trans)
        f.addRow("Edit", cr)
        v.addLayout(f)
        v.addWidget(_label("3 · SOUND AND WORDS", "kicker"))
        g = QFormLayout()
        vr = QHBoxLayout()
        self.voice = QComboBox()
        vr.addWidget(self.voice, 2)
        self.delivery = QComboBox()
        vr.addWidget(self.delivery, 1)
        g.addRow("Voice", vr)
        mr = QHBoxLayout()
        self.music = QComboBox()
        self.music.addItem("Composed music bed", "generate")
        self.music.addItem("Our own music file…", "file")
        self.music.addItem("No music", "none")
        self.music.currentIndexChanged.connect(self._music)
        mr.addWidget(self.music)
        self.music_file = ""
        self.music_lab = _label("", "hint")
        mr.addWidget(self.music_lab, 1)
        g.addRow("Music", mr)
        sr = QHBoxLayout()
        self.subs = QCheckBox("Burn in subtitles")
        self.subs.setChecked(True)
        sr.addWidget(self.subs)
        self.sub_pos = QComboBox()
        self.sub_pos.addItem("Bottom", "bottom")
        self.sub_pos.addItem("Middle", "middle")
        sr.addWidget(self.sub_pos)
        self.sub_size = QSlider(Qt.Horizontal)
        self.sub_size.setRange(0, 120)
        self.sub_size.setValue(0)
        self.sub_size.setToolTip("Subtitle size (left = automatic)")
        sr.addWidget(self.sub_size, 1)
        g.addRow("Subtitles", sr)
        br = QHBoxLayout()
        self.variants = QSpinBox()
        self.variants.setRange(1, 5)
        self.variants.setSuffix(" version(s)")
        self.variants.setToolTip("Several versions with different footage picks, to choose from")
        br.addWidget(self.variants)
        br.addStretch()
        g.addRow("Batch", br)
        v.addLayout(g)
        self.go = QPushButton("   Make the video")
        self.go.setObjectName("start")
        self.go.setIcon(th.icon("clapper", "#FFFFFF", 18, weight="fill"))
        self.go.clicked.connect(self.run)
        v.addWidget(self.go)
        return c

    # ------------------------------------------------------------ right: progress + results
    def _right(self):
        c = _card()
        v = QVBoxLayout(c)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(_label("Video Maker", "h2"))
        v.addWidget(_label("Topic or script in, finished video out: VERBATIM writes or reads the script, picks shots "
                           "from your footage and free stock, records the voiceover in any VERBATIM voice, adds "
                           "music and subtitles, and edits it to the voice.", "hint", wrap=True))
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        v.addWidget(self.status)
        self.results = QVBoxLayout()
        v.addLayout(self.results)
        v.addStretch()
        return c

    def refresh(self):
        try:                                       # share the voice and delivery lists with Voiceover
            vo = self.w.vo.create
            if vo.voice.count() == 0:
                vo.fill_voices()
            if self.voice.model() is not vo.voice.model():
                self.voice.setModel(vo.voice.model())
                self.delivery.setModel(vo.delivery.model())
            self.voice.setCurrentIndex(max(0, vo.voice.currentIndex()))
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ actions
    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Our footage", str(Path.home()))
        if d:
            self.folder.setText(d)
            self.use_local.setChecked(True)

    def keys(self):
        from . import videomaker

        for prov, url in (("pexels", "pexels.com/api"), ("pixabay", "pixabay.com/api/docs")):
            k, ok = QInputDialog.getText(self, "Stock footage keys",
                                         f"{prov.title()} API key (free at {url}; leave empty to keep the current one):",
                                         QLineEdit.Password)
            if ok and k.strip():
                videomaker.set_key(prov, k)
                (self.use_pexels if prov == "pexels" else self.use_pixabay).setChecked(True)

    def _music(self, *_):
        if self.music.currentData() == "file":
            p, _f = QFileDialog.getOpenFileName(self, "Music", str(Path.home()), "Audio (*.mp3 *.wav *.m4a *.flac)")
            self.music_file = p or ""
            self.music_lab.setText(Path(p).name if p else "")
            if not p:
                self.music.setCurrentIndex(0)

    def _request(self):
        from . import videomaker

        srcs = [s for s, b in (("local", self.use_local), ("pexels", self.use_pexels),
                               ("pixabay", self.use_pixabay)) if b.isChecked()]
        topic = self.topic.text().strip()
        return videomaker.VideoRequest(
            topic=topic, script=self.script.toPlainText(), title=(topic or "Video")[:60], lang=self.lang.currentData(),
            seconds=self.secs.value(), tone=self.tone.text(), writer=self.writer.currentData(),
            aspect=self.aspect.currentData(), fit=self.fit.currentData(), sources=srcs,
            local_folder=self.folder.text().strip(), clip_seconds=self.clip.value(),
            transition=self.trans.currentData(), voice=self.voice.currentData() or "",
            voice_name=self.voice.currentText(), delivery=self.delivery.currentData() or "",
            music=self.music.currentData(), music_file=self.music_file, subtitles=self.subs.isChecked(),
            sub_position=self.sub_pos.currentData(), sub_size=self.sub_size.value(), variants=self.variants.value())

    def write(self):
        from . import videomaker

        req = self._request()
        if not req.topic:
            QMessageBox.information(self, "Video Maker", "Type a topic first.")
            return
        self._bg(lambda p: videomaker.write_script(req), lambda text, err: (
            self.status.setText(err or "Script written — edit it as you like, then Make the video."),
            text and self.script.setPlainText(text)), "Writing the script…")

    def run(self):
        from .gui_shell import track
        from . import videomaker

        req = self._request()
        if not req.script.strip() and not req.topic:
            QMessageBox.information(self, "Video Maker", "Type a topic or a script.")
            return
        if not req.sources or ("local" in req.sources and not req.local_folder and len(req.sources) == 1):
            QMessageBox.information(self, "Video Maker", "Choose a folder of our footage, or tick Pexels / Pixabay "
                                    "stock (Stock keys…).")
            return
        out = self.w.s.output_dir
        self.go.setEnabled(False)
        self.bar.setVisible(True)
        self.worker = _Job(lambda p: videomaker.make(req, out, p))
        qt_workers.connect_main(self.worker.progress, lambda f, m: (self.bar.setValue(int(1000 * f)),
                                                                     self.status.setText(m)))
        qt_workers.connect_main(self.worker.done, self.done)
        track(self.w, self.worker, f"Video Maker: {req.title}", "download")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])

    def done(self, res, err):
        self.go.setEnabled(True)
        self.bar.setVisible(False)
        if err:
            self.status.setText("Could not make the video — " + err)
            return
        self.status.setText(f"Done — {len(res['videos'])} video(s), {res['duration']:.0f} s. Saved in "
                            f"{res['folder']}")
        while self.results.count():
            it = self.results.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        for p in res["videos"]:
            row = QHBoxLayout()
            box = QWidget()
            box.setLayout(row)
            row.addWidget(_label(Path(p).name, "fname"), 1)
            pl = QPushButton("▶ Play")
            pl.clicked.connect(lambda _=False, p=p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            row.addWidget(pl)
            fo = QPushButton("Show in folder")
            fo.setObjectName("link")
            fo.clicked.connect(lambda _=False, p=p: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).parent))))
            row.addWidget(fo)
            self.results.addWidget(box)
        if res.get("script") and not self.script.toPlainText().strip():
            self.script.setPlainText(res["script"])
        self.log.emit(f"Video made: {res['folder']}")

    def _bg(self, fn, then, msg):
        self.status.setText(msg)
        job = _Job(fn)
        qt_workers.connect_main(job.done, then)
        self._jobs = getattr(self, "_jobs", []) + [(job, qt_workers.start(job, job.run, [job.done]))]


_ = QVBoxLayout
