# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voice profile (3.12): make a learned voice actually sound like the person.

* Every sample with its quality score, problems and advice; untick bad ones.
* Edit what is said in each sample — the engines align the voice to this transcript, so a wrong one hurts.
* Add more recordings (different moods, questions, longer sentences) for range.
* Pick the cloning engine for this voice, or compare them all on a test line and keep the best.
* Lock the voice (fixed seed) so every take sounds the same.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import qt_workers
from .gui_voiceover import _Job, _label

ENGINE_NAMES = {"": "Best available", "fish": "Fish Audio S2 Pro (Mac)", "voxcpm": "VoxCPM2 (48 kHz, Hindi too)",
                "qwen-base": "Qwen3-TTS Base"}
TEST_LINES = {"en": "Every great story starts with a single voice. Let me tell you ours — it began with one idea.",
              "hi": "हर बड़ी कहानी एक आवाज़ से शुरू होती है। आइए, मैं आपको हमारी कहानी सुनाता हूँ।"}


class VoiceProfileDialog(QDialog):
    def __init__(self, parent, voice_id: str):
        super().__init__(parent)
        from . import voicelab

        self.cv = voicelab.migrate_samples(voicelab.get(voice_id))
        self.setWindowTitle(f"Voice profile — {self.cv.name}")
        self.resize(900, 640)
        v = QVBoxLayout(self)
        self.head = _label("", "h2")
        v.addWidget(self.head)
        self.advice = _label("", "hint", wrap=True)
        v.addWidget(self.advice)
        v.addWidget(_label("SAMPLES — the engines learn the voice from the ticked samples (best first, up to 24 s). "
                           "Fix the transcript if it is wrong.", "kicker"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Use", "Sample", "Quality", "What is said (edit if wrong)", "", ""])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        for c in (0, 1, 2, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        add = QPushButton("Add recordings…")
        add.clicked.connect(self.add)
        row.addWidget(add)
        row.addWidget(_label("Tip: add 3–5 short samples in different moods (calm, excited, a question).", "hint"), 1)
        v.addLayout(row)
        v.addWidget(_label("ENGINE AND CONSISTENCY", "kicker"))
        er = QHBoxLayout()
        er.addWidget(_label("Cloning engine", "sub"))
        self.engine = QComboBox()
        for k, n in ENGINE_NAMES.items():
            self.engine.addItem(n, k)
        self.engine.setCurrentIndex(max(0, self.engine.findData(self.cv.engine or "")))
        self.engine.currentIndexChanged.connect(self._save_engine)
        er.addWidget(self.engine)
        self.lock = QCheckBox("Lock this voice (same performance every time)")
        self.lock.setChecked(bool(self.cv.seed))
        self.lock.toggled.connect(self._save_engine)
        er.addWidget(self.lock)
        er.addStretch()
        v.addLayout(er)
        tr = QHBoxLayout()
        self.test = QLineEdit(TEST_LINES.get(self.cv.lang, TEST_LINES["en"]))
        tr.addWidget(self.test, 1)
        cmp_ = QPushButton("Compare engines")
        cmp_.setObjectName("primary")
        cmp_.setToolTip("Read the test line with every installed cloning engine; listen and keep the best")
        cmp_.clicked.connect(self.compare)
        tr.addWidget(cmp_)
        v.addLayout(tr)
        self.results = QWidget()
        self.rlay = QHBoxLayout(self.results)
        self.rlay.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.results)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        v.addWidget(self.status)
        self.fill()

    # ---------------------------------------------------------------- table
    def fill(self):
        cv = self.cv
        self.head.setText(f"{cv.name} — reference quality {cv.quality}/100 · "
                          f"{sum(1 for s in cv.samples if s.get('use', True))} of {len(cv.samples)} samples in use")
        tips = []
        for s in cv.samples:
            tips += s.get("issues", [])
        self.advice.setText("Problems found: " + " ".join(dict.fromkeys(tips)) if tips else
                            "No problems found in the samples.")
        self.table.blockSignals(True)
        self.table.setRowCount(len(cv.samples))
        for i, s in enumerate(cv.samples):
            use = QCheckBox()
            use.setChecked(bool(s.get("use", True)))
            use.toggled.connect(lambda on, i=i: self._set(i, use=on))
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(6, 0, 0, 0)
            hl.addWidget(use)
            self.table.setCellWidget(i, 0, w)
            self.table.setItem(i, 1, QTableWidgetItem(f"{s['file']} · {s.get('seconds', 0)} s"))
            q = int(s.get("quality", 0))
            qi = QTableWidgetItem(f"{q}/100 " + ("✓" if q >= 70 else "!" if q >= 50 else "✗"))
            qi.setToolTip("\n".join(s.get("issues", [])) or "Clean")
            self.table.setItem(i, 2, qi)
            ed = QLineEdit(s.get("text", ""))
            ed.editingFinished.connect(lambda i=i, ed=ed: self._set(i, text=ed.text()))
            self.table.setCellWidget(i, 3, ed)
            pl = QPushButton("▶")
            pl.setObjectName("link")
            pl.clicked.connect(lambda _=False, f=s["file"]: self.play(self.cv.folder / f))
            self.table.setCellWidget(i, 4, pl)
            rm = QPushButton("Remove")
            rm.setObjectName("link")
            rm.setEnabled(len(cv.samples) > 1)
            rm.clicked.connect(lambda _=False, i=i: self.remove(i))
            self.table.setCellWidget(i, 5, rm)
        self.table.blockSignals(False)

    def _set(self, i, text=None, use=None):
        from . import voicelab

        voicelab.set_sample(self.cv, i, text=text, use=use)
        self.cv = voicelab.get(self.cv.id)
        self.fill()

    def remove(self, i):
        from . import voicelab

        if QMessageBox.question(self, "Remove sample", "Remove this sample from the voice?") != QMessageBox.Yes:
            return
        voicelab.remove_sample(self.cv, i)
        self.cv = voicelab.get(self.cv.id)
        self.fill()

    def play(self, path: Path):
        try:
            from .gui_player import Media

            Media.get().load(str(path), self.cv.name, path.name)
        except Exception:  # noqa: BLE001
            pass

    def _save_engine(self, *_):
        from . import voicelab

        self.cv.engine = self.engine.currentData() or ""
        self.cv.seed = (self.cv.seed or 20261229) if self.lock.isChecked() else 0
        voicelab.save(self.cv)

    # ---------------------------------------------------------------- background work
    def _run(self, fn, then, msg):
        self.bar.setVisible(True)
        self.status.setText(msg)
        job = _Job(fn)
        self._job = job
        qt_workers.connect_main(job.done, lambda r, e: (self.bar.setVisible(False), then(r, e)))
        self._thread = qt_workers.start(job, job.run, [job.done])

    def add(self):
        from . import voicelab

        paths, _ = QFileDialog.getOpenFileNames(self, "More recordings of this voice", str(Path.home()),
                                                "Audio or video (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.mp4 *.mov)")
        if not paths:
            return
        cv = self.cv

        def work(*_):
            out = []
            for p in paths:
                out.append(voicelab.add_sample(cv, p))
            return out

        def then(res, err):
            self.cv = voicelab.get(cv.id)
            self.fill()
            self.status.setText(err or f"Added {len(res or [])} sample(s).")
        self._run(work, then, "Cleaning and scoring the recordings…")

    def compare(self):
        from . import hdvoice

        lang = self.cv.lang or "en"
        engines = [k for k in hdvoice.CLONE_ENGINES if hdvoice.clone_ok(k, lang)]
        if not engines:
            QMessageBox.information(self, "Compare engines", "No HD cloning engine is installed for this language. "
                                    "Install one from Voiceover › Get HD voices (VoxCPM2 covers Hindi).")
            return
        text, vid, folder = self.test.text().strip(), "hd:my:" + self.cv.slug, self.cv.folder

        def work(*_):
            from .voicelab import write_wav

            out = []
            for k in engines:
                from . import voicelab

                cv = voicelab.get(self.cv.id)
                old = cv.engine
                cv.engine = k
                voicelab.save(cv)
                try:
                    a, sr = hdvoice.speak(text, lang, vid, {"review": True})
                    p = folder / f"compare-{k}.wav"
                    write_wav(p, a, sr)
                    out.append((k, p))
                finally:
                    cv = voicelab.get(self.cv.id)
                    cv.engine = old
                    voicelab.save(cv)
            return out

        def then(res, err):
            while self.rlay.count():
                it = self.rlay.takeAt(0)
                if it.widget():
                    it.widget().hide()
                    it.widget().deleteLater()
            if err:
                self.status.setText("Comparison stopped: " + err[-300:])
                return
            for k, p in res or []:
                b = QPushButton(f"▶ {ENGINE_NAMES.get(k, k)}")
                b.clicked.connect(lambda _=False, p=p: self.play(p))
                self.rlay.addWidget(b)
                keep = QPushButton("Keep")
                keep.setObjectName("link")
                keep.clicked.connect(lambda _=False, k=k: (self.engine.setCurrentIndex(self.engine.findData(k)),
                                                           self.status.setText(f"{ENGINE_NAMES[k]} is now this "
                                                                               "voice's engine.")))
                self.rlay.addWidget(keep)
            self.rlay.addStretch()
            self.status.setText("Listen to each and press Keep under the one that sounds most like the person.")
        self._run(work, then, f"Reading the test line with {len(engines)} engine(s)…")


def open_profile(parent, voice_id: str):
    if not voice_id or not voice_id.split(":")[-1]:
        return
    vid = voice_id
    if vid.startswith("hd:my:"):
        vid = "my:" + vid[6:]
    if not vid.startswith("my:"):
        QMessageBox.information(parent, "Voice profile", "Voice profiles are for voices learned from recordings.")
        return
    VoiceProfileDialog(parent, vid).exec()


_ = Qt
