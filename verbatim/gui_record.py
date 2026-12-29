# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Record a voice sample (3.12) — read a prompt into the microphone; the transcript is then known exactly.

The idea of recording straight into the cloning tool comes from Real-Time-Voice-Cloning's toolbox (MIT,
© 2019 Corentin Jemine); the prompts are chosen to cover the sounds of each language."""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

PROMPTS = {
    "en": ["The quick brown fox jumps over the lazy dog, and the five boxing wizards jump quickly.",
           "Every great story starts with a single voice — let me tell you how ours began.",
           "Would you believe it? We finished the whole project two days early!",
           "Please call Stella and ask her to bring these things with her from the store.",
           "Honestly, I think the calm, quiet moments are where the best ideas are born."],
    "hi": ["हर बड़ी कहानी एक आवाज़ से शुरू होती है, और आज मैं आपको हमारी कहानी सुनाता हूँ।",
           "क्या आप यकीन करेंगे? हमने पूरा काम दो दिन पहले ही खत्म कर दिया!",
           "सुबह की ठंडी हवा में चाय की खुशबू पूरे घर में फैल गई।",
           "कृपया ध्यान दें, अगली ट्रेन प्लेटफ़ॉर्म नंबर तीन पर आ रही है।"],
}
SR = 44100


class RecordDialog(QDialog):
    def __init__(self, parent, lang: str = "en"):
        super().__init__(parent)
        self.setWindowTitle("Record a sample")
        self.setMinimumWidth(560)
        self.frames: list[np.ndarray] = []
        self.stream = None
        self.path = ""
        self.text = ""
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Read the line below in your normal voice, about a hand's width from the microphone, in a "
                           "quiet room. 8–15 seconds is ideal."))
        self.prompt = QComboBox()
        for t in PROMPTS.get(lang, PROMPTS["en"]):
            self.prompt.addItem(t)
        self.prompt.setEditable(True)
        v.addWidget(self.prompt)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        v.addWidget(self.level)
        self.clock = QLabel("0.0 s")
        v.addWidget(self.clock)
        row = QHBoxLayout()
        self.rec = QPushButton("● Record")
        self.rec.setObjectName("primary")
        self.rec.clicked.connect(self.toggle)
        row.addWidget(self.rec)
        self.keep = QPushButton("Use this take")
        self.keep.setEnabled(False)
        self.keep.clicked.connect(self.use)
        row.addWidget(self.keep)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.t0 = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.tick)

    def toggle(self):
        if self.stream is None:
            try:
                import sounddevice as sd
            except Exception as exc:  # noqa: BLE001
                self.status.setText(f"No microphone access: {exc}")
                return
            self.frames = []
            self._peak = 0.0

            def cb(indata, _n, _t, _s):
                a = indata[:, 0].copy()
                self.frames.append(a)
                self._peak = float(np.abs(a).max())
            try:
                self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=cb)
                self.stream.start()
            except Exception as exc:  # noqa: BLE001
                self.stream = None
                self.status.setText(f"Could not open the microphone: {exc}")
                return
            self.t0 = time.time()
            self.timer.start()
            self.rec.setText("■ Stop")
            self.keep.setEnabled(False)
        else:
            self.stream.stop()
            self.stream.close()
            self.stream = None
            self.timer.stop()
            self.rec.setText("● Record again")
            a = np.concatenate(self.frames) if self.frames else np.zeros(0, np.float32)
            from .voicequality import preprocess_reference, quality

            q = quality(preprocess_reference(a, SR), SR, music=False)
            self.status.setText(f"Quality {q.score}/100 — " + (" ".join(q.issues) or "clean.") +
                                (" " + " ".join(q.tips[:1]) if q.tips else ""))
            self.keep.setEnabled(len(a) > SR * 2)

    def tick(self):
        self.level.setValue(int(min(1.0, getattr(self, "_peak", 0.0) * 1.4) * 100))
        self.clock.setText(f"{time.time() - self.t0:.1f} s")

    def use(self):
        from .voicelab import write_wav

        a = np.concatenate(self.frames)
        self.path = str(Path(tempfile.mkdtemp()) / "recorded.wav")
        write_wav(Path(self.path), a, SR)
        self.text = self.prompt.currentText().strip()
        self.accept()
