# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Live Call page (3.9): record a call from the microphone and the computer's sound, caption it live, re-check it,
and finish with the full-accuracy transcript before sharing."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from . import qt_workers
from . import ui_theme as th
from .gui_player import Media, fmt, save_copy
from .gui_voiceover import _card, _Job, _label, _t


class LivePage(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.session = None
        self.final = {}
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        h.addWidget(self._controls())
        h.addWidget(self._transcript(), 1)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.tick)

    # ------------------------------------------------------------ left: sources + record
    def _controls(self):
        c = _card()
        c.setFixedWidth(330)
        v = QVBoxLayout(c)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(9)
        v.addWidget(_label("Record a call", "h2"))
        v.addWidget(_label("Teams, Zoom, Meet, WhatsApp, phone on speaker — anything the computer plays, plus your "
                           "microphone.", "hint", wrap=True))
        v.addWidget(_label("MICROPHONE (YOU)", "kicker"))
        self.mic = QComboBox()
        v.addWidget(self.mic)
        self.use_sys = QCheckBox("Also record the computer's sound")
        self.use_sys.setChecked(True)
        v.addWidget(self.use_sys)
        self.sys = QComboBox()
        v.addWidget(self.sys)
        self.sys_note = _label("", "hint", wrap=True)
        v.addWidget(self.sys_note)
        v.addWidget(_label("LANGUAGE", "kicker"))
        self.lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "it", "pt", "nl", "pl", "ru", "uk", "ar", "ja", "zh", "ko", "ta",
                     "te", "mr", "bn", "gu"):
            self.lang.addItem(LANG_NAMES.get(code, code), code)
        v.addWidget(self.lang)
        v.addWidget(_label("NAMES AND TERMS IN THIS CALL", "kicker"))
        self.context = QLineEdit()
        self.context.setPlaceholderText("e.g. Tata Power-DDL, Rakschit, JK Cement, OKR")
        self.context.setToolTip("Like Teams, VERBATIM uses the names and jargon of the meeting to spell them right")
        v.addWidget(self.context)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Call title (optional)")
        v.addWidget(self.title)
        mrow = QHBoxLayout()
        mrow.addWidget(_label("You", "hint"))
        self.lvl_you = QProgressBar()
        self.lvl_call = QProgressBar()
        for b, name in ((self.lvl_you, "You"), (self.lvl_call, "Call")):
            b.setRange(0, 100)
            b.setTextVisible(False)
            b.setFixedHeight(8)
            if name == "Call":
                mrow.addWidget(_label("Call", "hint"))
            mrow.addWidget(b, 1)
        v.addLayout(mrow)
        self.clock = _label("00:00", "display")
        self.clock.setAlignment(Qt.AlignCenter)
        v.addWidget(self.clock)
        self.rec = QPushButton("   Start recording")
        self.rec.setObjectName("start")
        self.rec.setIcon(th.icon("record", "#FFFFFF", 18, weight="fill"))
        self.rec.setCursor(Qt.PointingHandCursor)
        self.rec.clicked.connect(self.toggle)
        v.addWidget(self.rec)
        self.status = _label("Tell everyone on the call that it is being recorded and transcribed.", "hint",
                             wrap=True)
        v.addWidget(self.status)
        v.addStretch()
        v.addWidget(_label("EARLIER CALLS", "kicker"))
        self.hist = QVBoxLayout()
        self.hist.setSpacing(2)
        v.addLayout(self.hist)
        return c

    # ------------------------------------------------------------ right: live transcript + final
    def _transcript(self):
        c = _card()
        v = QVBoxLayout(c)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(_label("Live transcript", "h2"))
        top.addStretch()
        self.legend = _label("Underlined = corrected by the re-check", "hint")
        top.addWidget(self.legend)
        v.addLayout(top)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setObjectName("liveView")
        v.addWidget(self.view, 1)
        self.fbar = QProgressBar()
        self.fbar.setRange(0, 1000)
        self.fbar.setTextVisible(False)
        self.fbar.setVisible(False)
        v.addWidget(self.fbar)
        self.fstatus = _label("", "hint", wrap=True)
        v.addWidget(self.fstatus)
        row = QHBoxLayout()
        self.b_final = QPushButton("  Re-check && finalise")
        self.b_final.setObjectName("primary")
        self.b_final.setToolTip("Runs the whole recording through the full-accuracy Transcribe pipeline and shows "
                                "every word it corrected")
        self.b_final.clicked.connect(self.finalise)
        row.addWidget(self.b_final)
        self.b_play = QPushButton("▶  Recording")
        self.b_play.setObjectName("ghost")
        self.b_play.clicked.connect(self.play)
        row.addWidget(self.b_play)
        self.b_docx = QPushButton("⬇  Word")
        self.b_docx.setObjectName("dl")
        self.b_docx.clicked.connect(lambda: self.save("docx"))
        row.addWidget(self.b_docx)
        self.b_txt = QPushButton("⬇  Text")
        self.b_txt.setObjectName("dl")
        self.b_txt.clicked.connect(lambda: self.save("txt"))
        row.addWidget(self.b_txt)
        self.b_srt = QPushButton("⬇  Subtitles")
        self.b_srt.setObjectName("dl")
        self.b_srt.clicked.connect(lambda: self.save("srt"))
        row.addWidget(self.b_srt)
        row.addStretch()
        self.b_folder = QPushButton("Show in folder")
        self.b_folder.setObjectName("link")
        self.b_folder.clicked.connect(lambda: self.folder and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))))
        row.addWidget(self.b_folder)
        v.addLayout(row)
        self.folder = None
        self.paint_buttons()
        return c

    # ------------------------------------------------------------ data
    def refresh(self):
        from . import live

        cur_m, cur_s = self.mic.currentData(), self.sys.currentData()
        self.mic.clear()
        self.sys.clear()
        try:
            mics, system = live.sources()
        except Exception:  # noqa: BLE001
            mics, system = [], []
        for s in mics:
            self.mic.addItem(s.name, s.id)
        self.mic.addItem("No microphone", "")
        for s in system:
            self.sys.addItem(s.name, s.id)
        if not system:
            self.sys.addItem("Computer sound is not available here", "")
            ok, why = live.mac_system_audio_available()
            self.sys_note.setText("To record the other people, install a free loopback device (BlackHole on Mac) "
                                  "and choose it here." + (f" ({why})" if why and not ok else ""))
        else:
            self.sys_note.setText("macOS asks once for “Screen & System Audio Recording” permission — only sound is "
                                  "recorded." if system[0].id == "sys:mac" else "")
        for box, cur in ((self.mic, cur_m), (self.sys, cur_s)):
            i = box.findData(cur) if cur else -1
            if i >= 0:
                box.setCurrentIndex(i)
        i = self.lang.findData(getattr(self.w.s, "language", "en") or "en")
        if i >= 0 and not self.session:
            self.lang.setCurrentIndex(i)
        self.fill_history()

    def fill_history(self):
        from . import live

        while self.hist.count():
            it = self.hist.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        for p in live.history(self.w.s.output_dir)[:6]:
            b = QPushButton(p.name[:44])
            b.setObjectName("listRow")
            b.clicked.connect(lambda _=False, p=p: self.open_past(p))
            self.hist.addWidget(b)

    def open_past(self, folder: Path):
        import json

        from .live import Phrase

        self.folder = folder
        self.phrases = []
        try:
            self.phrases = [Phrase(**x) for x in json.loads((folder / "live captions.json").read_text(encoding="utf-8"))]
        except Exception:  # noqa: BLE001
            pass
        try:
            self.final = json.loads((folder / "corrections.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            self.final = {}
        self.render()
        self.paint_buttons()

    # ------------------------------------------------------------ record
    def toggle(self):
        if self.session:
            self.stop()
        else:
            self.start()

    def start(self):
        from . import live

        mic = self.mic.currentData() or ""
        sys_src = (self.sys.currentData() or "") if self.use_sys.isChecked() else ""
        if not mic and not sys_src:
            QMessageBox.information(self, "Live call", "Choose a microphone or the computer's sound.")
            return
        self.phrases = []
        self.final = {}
        self.view.clear()
        try:
            self.session = live.LiveSession(self.w.s.output_dir, mic, sys_src, self.lang.currentData(),
                                            self.context.text().strip(),
                                            on_phrase=qt_workers.main_thread(self.on_phrase),
                                            on_status=qt_workers.main_thread(self.status.setText),
                                            title=self.title.text().strip())
            self.session.start()
        except Exception as exc:  # noqa: BLE001
            self.session = None
            QMessageBox.warning(self, "Live call", str(exc))
            return
        self.folder = self.session.folder
        self.rec.setText("   Stop recording")
        self.rec.setIcon(th.icon("stop", "#FFFFFF", 18, weight="fill"))
        self.timer.start()
        self.paint_buttons()
        self.log.emit(f"Live call recording: {self.folder}")

    def stop(self):
        s = self.session
        self.timer.stop()
        self.rec.setEnabled(False)
        self.rec.setText("   Finishing…")
        self.status.setText("Finishing the last phrases…")

        def work(p):
            s.stop()
            s.join_captions(90)
            s.save_live()
            return True

        def done(_r, err):
            self.session = None
            self.rec.setEnabled(True)
            self.rec.setText("   Start recording")
            self.rec.setIcon(th.icon("record", "#FFFFFF", 18, weight="fill"))
            self.status.setText("Saved. Press “Re-check & finalise” for the full-accuracy transcript." if not err
                                else err)
            self.paint_buttons()
            self.fill_history()
            if not err and self.phrases:
                self.finalise()
        self.sworker = _Job(work)
        qt_workers.connect_main(self.sworker.done, done)
        self.sthread = qt_workers.start(self.sworker, self.sworker.run, [self.sworker.done])

    def tick(self):
        s = self.session
        if not s:
            return
        self.clock.setText(fmt(int(s.elapsed() * 1000)))
        lv = s.levels()
        self.lvl_you.setValue(int(min(100, 400 * lv.get("you", 0))))
        self.lvl_call.setValue(int(min(100, 400 * lv.get("call", 0))))

    def on_phrase(self, i, p, update):
        while len(self.phrases) <= i:
            self.phrases.append(p)
        self.phrases[i] = p
        self.render()

    def render(self):
        t = _t()
        parts = []
        for p in getattr(self, "phrases", []):
            who = html.escape(p.speaker)
            col = t["accent"] if p.speaker == "You" else t["ink"]
            text = html.escape(p.text)
            if p.corrected:
                text = f"<u title='was: {html.escape(p.first)}'>{text}</u>"
            parts.append(f"<p style='margin:0 0 8px 0'><span style='color:{t['sub']};font-size:11px'>"
                         f"{_ts(p.start)}</span>&nbsp; <b style='color:{col}'>{who}</b><br>{text}</p>")
        ch = self.final.get("changes") if self.final else None
        if ch is not None:
            parts.append(f"<hr><p><b>Final transcript ready.</b> {len(ch)} correction(s) from the full-accuracy "
                         f"pass:</p>")
            for c in ch[:60]:
                parts.append(f"<p style='margin:0 0 4px 0'><s style='color:{t['sub']}'>{html.escape(c['live']) or '—'}"
                             f"</s> → <b>{html.escape(c['final']) or '—'}</b></p>")
        self.view.setHtml("".join(parts))
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ------------------------------------------------------------ finalise + outputs
    def finalise(self):
        if not self.folder or self.session:
            return
        from . import live

        settings = self.w.collect_settings() if hasattr(self.w, "collect_settings") else self.w.s
        try:
            settings.language = self.lang.currentData()
        except Exception:  # noqa: BLE001
            pass
        folder, phrases, ctx = self.folder, list(getattr(self, "phrases", [])), self.context.text().strip()
        self.fbar.setVisible(True)
        self.b_final.setEnabled(False)
        self.fworker = _Job(lambda p: live.finalize(folder, settings, phrases, ctx, p))
        qt_workers.connect_main(self.fworker.progress, lambda f, m: (self.fbar.setValue(int(1000 * f)),
                                                                      self.fstatus.setText(m)))

        def done(res, err):
            self.fbar.setVisible(False)
            self.b_final.setEnabled(True)
            if err:
                self.fstatus.setText("The final pass failed — " + err)
                return
            self.final = res
            self.fstatus.setText(f"Final transcript ready — {len(res['changes'])} correction(s). Download it below.")
            self.render()
            self.paint_buttons()
            self.log.emit(f"Live call finalised: {folder}")
        qt_workers.connect_main(self.fworker.done, done)
        from .gui_shell import track

        track(self.w, self.fworker, "Live call: final transcript", "transcribe")
        self.fthread = qt_workers.start(self.fworker, self.fworker.run, [self.fworker.done])

    def outputs(self) -> dict:
        return (self.final or {}).get("outputs", {}) if self.final else {}

    def paint_buttons(self):
        o = self.outputs()
        rec = bool(self.folder and (Path(self.folder) / "call.wav").exists())
        self.b_play.setEnabled(rec and not self.session)
        self.b_final.setEnabled(rec and not self.session)
        self.b_folder.setEnabled(bool(self.folder))
        for b, k in ((self.b_docx, "docx"), (self.b_txt, "txt"), (self.b_srt, "srt")):
            live_txt = self.folder and k == "txt" and (Path(self.folder) / "live captions.txt").exists()
            b.setEnabled(bool(o.get(k) and Path(o[k]).exists()) or bool(live_txt))

    def save(self, kind: str):
        o = self.outputs()
        p = o.get(kind)
        if not p and kind == "txt" and self.folder:
            p = str(Path(self.folder) / "live captions.txt")
        if p and Path(p).exists():
            save_copy(self, p)

    def play(self):
        if self.folder:
            Media.get().load(str(Path(self.folder) / "call.wav"), Path(self.folder).name, "Live call")


def _ts(t: float) -> str:
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"
