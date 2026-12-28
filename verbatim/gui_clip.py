# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Section editor (3.10): pick part of any audio or video on its waveform, play it, export it (WAV / MP3 / MP4),
or hand it to Extract Audio / Transcribe."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .gui_player import Media, fmt

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm", ".mxf", ".mts"}


def peaks(path: str, n: int = 2000) -> tuple[np.ndarray, float]:
    from .soundtrack import decode

    a = decode(path, 8000, 1)[:, 0]
    secs = len(a) / 8000
    if len(a) < n:
        return np.abs(a), secs
    k = len(a) // n
    return np.abs(a[:k * n]).reshape(n, k).max(1), secs


class Waveform(QWidget):
    changed = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(120)
        self.p = np.zeros(1)
        self.secs = 1.0
        self.a, self.b = 0.0, 0.0
        self._drag = None
        self.playhead = -1.0
        self.setMouseTracking(True)

    def set_data(self, p: np.ndarray, secs: float):
        self.p = p / (p.max() or 1.0)
        self.secs = max(0.01, secs)
        self.a, self.b = 0.0, self.secs
        self.update()

    def set_sel(self, a: float, b: float):
        self.a, self.b = max(0.0, min(a, b)), min(self.secs, max(a, b))
        self.update()

    def _t(self, x: float) -> float:
        return max(0.0, min(self.secs, x / max(1, self.width()) * self.secs))

    def _x(self, t: float) -> float:
        return t / self.secs * self.width()

    def mousePressEvent(self, e):
        t = self._t(e.position().x())
        tol = self.secs * 8 / max(1, self.width())
        if abs(t - self.a) < tol:
            self._drag = "a"
        elif abs(t - self.b) < tol:
            self._drag = "b"
        else:
            self._drag = "new"
            self.a = self.b = t

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        t = self._t(e.position().x())
        if self._drag == "a":
            self.a = t
        else:
            self.b = t
        if self.a > self.b:
            self.a, self.b = self.b, self.a
            self._drag = "a" if self._drag == "b" else "b"
        self.update()
        self.changed.emit(self.a, self.b)

    def mouseReleaseEvent(self, e):
        self._drag = None
        if self.b - self.a < 0.05:
            self.a, self.b = 0.0, self.secs
        self.update()
        self.changed.emit(self.a, self.b)

    def paintEvent(self, _e):
        from . import gui

        t = gui.T
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        qp.fillRect(self.rect(), QColor(t["card2"]))
        sel = QRectF(self._x(self.a), 0, max(1.0, self._x(self.b) - self._x(self.a)), h)
        qp.fillRect(sel, QColor(t["accent"]).lighter(100).darker(160))
        n = len(self.p)
        qp.setPen(QPen(QColor(t["accent"]), 1))
        mid = h / 2
        for i in range(0, w, 2):
            v = float(self.p[min(n - 1, int(i / w * n))]) * (h * 0.45)
            qp.drawLine(QPointF(i, mid - v), QPointF(i, mid + v))
        qp.setPen(QPen(QColor(t["ink"]), 2))
        for x in (self._x(self.a), self._x(self.b)):
            qp.drawLine(QPointF(x, 0), QPointF(x, h))
        qp.end()


class ClipEditor(QDialog):
    """Returns the chosen (start, end) in .section when the user presses “Use this section”."""

    def __init__(self, parent, path: str, use_label: str = ""):
        super().__init__(parent)
        self.path = path
        self.section = None
        self.setWindowTitle(f"Select a section — {Path(path).name}")
        self.resize(900, 320)
        v = QVBoxLayout(self)
        self.wave = Waveform()
        v.addWidget(QLabel("Drag across the waveform to choose a section; drag its edges to adjust."))
        v.addWidget(self.wave, 1)
        row = QHBoxLayout()
        self.a = QDoubleSpinBox()
        self.b = QDoubleSpinBox()
        for sp, lab in ((self.a, "Start"), (self.b, "End")):
            sp.setDecimals(2)
            sp.setSuffix(" s")
            sp.setSingleStep(0.1)
            row.addWidget(QLabel(lab))
            row.addWidget(sp)
            sp.valueChanged.connect(self.from_spins)
        self.len = QLabel("")
        row.addWidget(self.len)
        row.addStretch()
        play = QPushButton("▶  Play section")
        play.clicked.connect(self.play)
        row.addWidget(play)
        v.addLayout(row)
        row2 = QHBoxLayout()
        for text, kind in (("Export WAV", "wav"), ("Export MP3", "mp3")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, k=kind: self.export(k))
            row2.addWidget(b)
        if Path(path).suffix.lower() in VIDEO_EXT:
            b = QPushButton("Export video (MP4)")
            b.clicked.connect(lambda: self.export("mp4"))
            row2.addWidget(b)
        row2.addStretch()
        if use_label:
            use = QPushButton(use_label)
            use.setObjectName("primary")
            use.clicked.connect(self.use)
            row2.addWidget(use)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row2.addWidget(close)
        v.addLayout(row2)
        self.wave.changed.connect(self.from_wave)
        try:
            p, secs = peaks(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Section", str(exc))
            p, secs = np.zeros(10), 1.0
        self.wave.set_data(p, secs)
        for sp in (self.a, self.b):
            sp.setRange(0, secs)
        self.from_wave(0.0, secs)

    def from_wave(self, a, b):
        for sp, val in ((self.a, a), (self.b, b)):
            sp.blockSignals(True)
            sp.setValue(val)
            sp.blockSignals(False)
        self.len.setText(f"{fmt(int(a * 1000))} – {fmt(int(b * 1000))}  ·  {b - a:.1f} s")

    def from_spins(self, *_):
        self.wave.set_sel(self.a.value(), self.b.value())
        self.from_wave(self.wave.a, self.wave.b)

    def play(self):
        Media.get().load(self.path, Path(self.path).stem, "Section", start=self.wave.a, end=self.wave.b)

    def use(self):
        self.section = (self.wave.a, self.wave.b)
        self.accept()

    def export(self, kind: str):
        a, b = self.wave.a, self.wave.b
        default = Path.home() / "Downloads" / f"{Path(self.path).stem} ({a:.0f}-{b:.0f}s).{kind}"
        dest, _ = QFileDialog.getSaveFileName(self, "Export section", str(default), f"*.{kind}")
        if not dest:
            return
        try:
            export_section(self.path, a, b, dest, kind)
            QMessageBox.information(self, "Exported", f"Saved {Path(dest).name}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export", str(exc))


def export_section(src: str, a: float, b: float, dest: str, kind: str) -> str:
    """Frame-accurate cut: re-encodes, so the section starts exactly where it was chosen."""
    from .audio import ffmpeg_path

    args = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", src]
    if kind == "wav":
        args += ["-vn", "-c:a", "pcm_s24le"]
    elif kind == "mp3":
        args += ["-vn", "-c:a", "libmp3lame", "-b:a", "320k"]
    else:
        args += ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a",
                 "192k", "-movflags", "+faststart"]
    r = subprocess.run(args + [dest], capture_output=True, text=True, errors="replace",
                       creationflags=0x08000000 if __import__("os").name == "nt" else 0)
    if r.returncode != 0 or not Path(dest).exists():
        raise RuntimeError("Could not export the section: " + r.stderr[-300:])
    return dest
