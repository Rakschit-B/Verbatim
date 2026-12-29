# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voiceover Creator page: script → "Voice only" and "Voice + music", side by side, ready to play and download."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                               QSlider, QVBoxLayout, QWidget)

from . import qt_workers
from . import ui_theme as th
from .gui_player import Cover, Media, fmt, save_copy


def _t() -> dict:
    from . import gui

    return gui.T


def _label(text="", name=None, wrap=False):
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _card(name="card"):
    f = QFrame()
    f.setObjectName(name)
    return f


class _Job(QObject):
    progress = Signal(float, str)
    done = Signal(object, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(lambda f, m: self.progress.emit(float(f), str(m))), "")
        except Exception as exc:
            self.done.emit(None, f"{type(exc).__name__}: {exc}")


class OutputCard(QFrame):
    """One result ("Voice only" / "Voice + music"): play in the player bar, download MP3 or WAV."""

    def __init__(self, title: str, glyph: str, seed: int):
        super().__init__()
        self.setObjectName("card2")
        self.title = title
        self.files: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.cover = Cover(54)
        self.cover.set(glyph, seed)
        top.addWidget(self.cover)
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(_label(title, "tileTitle"))
        self.meta = _label("Not made yet", "hint")
        info.addWidget(self.meta)
        top.addLayout(info, 1)
        self.play = QPushButton()
        self.play.setObjectName("playBtn")
        self.play.setIcon(th.icon("play", _t()["bg"], 18, weight="fill"))
        self.play.clicked.connect(self.on_play)
        top.addWidget(self.play)
        v.addLayout(top)
        row = QHBoxLayout()
        self.mp3 = QPushButton("⬇  MP3")
        self.mp3.setObjectName("dl")
        self.mp3.clicked.connect(lambda: self.save("MP3"))
        self.wav = QPushButton("⬇  WAV")
        self.wav.setObjectName("dl")
        self.wav.clicked.connect(lambda: self.save("WAV"))
        self.folder = QPushButton("Show in folder")
        self.folder.setObjectName("link")
        self.folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.main()).parent))))
        row.addWidget(self.mp3)
        row.addWidget(self.wav)
        row.addStretch()
        row.addWidget(self.folder)
        v.addLayout(row)
        self.set({}, 0)

    def main(self) -> str:
        return self.files.get("MP3") or self.files.get("WAV") or ""

    def set(self, files: dict, seconds: float, note: str = ""):
        self.files = {k: v for k, v in files.items() if v and Path(v).exists()}
        ok = bool(self.files)
        for b in (self.play, self.mp3, self.wav, self.folder):
            b.setEnabled(ok)
        self.mp3.setEnabled("MP3" in self.files)
        self.wav.setEnabled("WAV" in self.files)
        self.meta.setText((f"{fmt(int(seconds * 1000))}  ·  {note}" if note else fmt(int(seconds * 1000))) if ok
                          else "Not made yet")

    def on_play(self):
        if self.main():
            Media.get().load(self.main(), self.title, "Voiceover")

    def save(self, kind: str):
        p = self.files.get(kind)
        if p:
            save_copy(self, p)


class VoiceoverCreator(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.thread = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        h.addWidget(self._editor(), 1)
        h.addWidget(self._results())

    # ------------------------------------------------------------ left: script + choices
    def _editor(self):
        c = _card()
        outer = QVBoxLayout(c)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Title — e.g. “JK Cement 30 s brand film”")
        v.addWidget(self.title)
        self.script = QPlainTextEdit()
        self.script.setObjectName("script")
        self.script.setPlaceholderText("Write or paste your script.\n\nA blank line between paragraphs gives a longer, "
                                       "breathing pause — and the music swells there.")
        self.script.setMinimumHeight(220)
        self.script.textChanged.connect(self.count)
        v.addWidget(self.script, 2)
        trow = QHBoxLayout()
        trow.addWidget(_label("Direct any sentence: start it with [whisper] [excited] [sad] [calm] [serious] "
                              "[urgent] [warm].", "hint", wrap=True), 1)
        pron = QPushButton("Pronunciations…")
        pron.setObjectName("link")
        pron.setToolTip("Teach VERBATIM how to say names, brands and acronyms (e.g. DDL → D D L)")
        pron.clicked.connect(self.edit_pronunciations)
        trow.addWidget(pron)
        v.addLayout(trow)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(_label("Language", "sub"))
        self.lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko", "ru", "ta", "te", "mr", "gu",
                     "kn", "ml", "pa", "ur", "he", "tr", "id", "bn"):
            self.lang.addItem(LANG_NAMES.get(code, code), code)
        self.lang.currentIndexChanged.connect(self.fill_voices)
        row.addWidget(self.lang)
        row.addWidget(_label("Voice", "sub"))
        self.voice = QComboBox()
        self.voice.setMinimumContentsLength(22)
        row.addWidget(self.voice, 1)
        self.counter = _label("", "hint")
        row.addWidget(self.counter)
        v.addLayout(row)
        hrow = QHBoxLayout()
        self.hd_btn = QPushButton("  Get HD voices…")
        self.hd_btn.setObjectName("ghost")
        self.hd_btn.setIcon(th.icon("sparkle", _t()["ink"], 16))
        self.hd_btn.setToolTip("Fish Audio S2 Pro and Qwen3-TTS — the large expressive voice models, on your computer")
        self.hd_btn.clicked.connect(self.get_hd)
        hrow.addWidget(self.hd_btn)
        self.design_btn = QPushButton("  Design a voice…")
        self.design_btn.setObjectName("ghost")
        self.design_btn.setIcon(th.icon("wand", _t()["ink"], 16))
        self.design_btn.setToolTip("Describe a voice in words — VERBATIM creates it (Qwen3-TTS VoiceDesign)")
        self.design_btn.clicked.connect(self.design_voice)
        hrow.addWidget(self.design_btn)
        self.hd_note = _label("", "hint", wrap=True)
        hrow.addWidget(self.hd_note, 1)
        v.addLayout(hrow)
        v.addWidget(_label("STYLE", "kicker"))
        self.style_grid = QGridLayout()
        self.style_grid.setSpacing(8)
        v.addLayout(self.style_grid)
        srow = QHBoxLayout()
        learn = QPushButton("  Learn a style from audio…")
        learn.setObjectName("ghost")
        learn.setIcon(th.icon("magic", _t()["ink"], 16))
        learn.setToolTip("Give VERBATIM a reference voiceover — it measures pace, melody, pauses and tone and saves "
                         "it as a style you can reuse")
        learn.clicked.connect(self.learn)
        srow.addWidget(learn)
        self.style_about = _label("", "hint", wrap=True)
        srow.addWidget(self.style_about, 1)
        v.addLayout(srow)
        drow = QHBoxLayout()
        drow.addWidget(_label("Delivery", "sub"))
        self.delivery = QComboBox()
        self.delivery.setToolTip("How the read is paced: speed, where and how long it pauses, how much the voice "
                                 "rises and falls. Learned from recordings as numbers only — never the voice itself.")
        self.delivery.currentIndexChanged.connect(self._delivery_about)
        drow.addWidget(self.delivery, 1)
        dl = QPushButton("  Learn delivery…")
        dl.setObjectName("ghost")
        dl.setIcon(th.icon("magic", _t()["ink"], 16))
        dl.setToolTip("Measure the pacing, pauses and melody of a recording you have the right to use")
        dl.clicked.connect(self.learn_delivery)
        drow.addWidget(dl)
        self.flow = QCheckBox("Read as passages")
        self.flow.setChecked(True)
        self.flow.setToolTip("HD voices read a whole paragraph at once, so sentences flow into each other like a "
                             "person reading — instead of one sentence at a time")
        drow.addWidget(self.flow)
        self.match_btn = QPushButton("Design a matching voice…")
        self.match_btn.setObjectName("ghost")
        self.match_btn.setToolTip("Create an original HD voice whose character suits this delivery (Qwen3-TTS "
                                  "VoiceDesign) — described in words, not copied from anyone")
        self.match_btn.clicked.connect(lambda: self.design_voice(self._delivery_preset()))
        drow.addWidget(self.match_btn)
        v.addLayout(drow)
        self.delivery_about = _label("", "hint", wrap=True)
        v.addWidget(self.delivery_about)
        prow = QHBoxLayout()
        prow.addWidget(_label("Pace", "sub"))
        self.pace = QSlider(Qt.Horizontal)
        self.pace.setRange(80, 120)
        self.pace.setValue(100)
        self.pace_lab = _label("1.00×", "time")
        self.pace.valueChanged.connect(lambda x: self.pace_lab.setText(f"{x / 100:.2f}×"))
        prow.addWidget(self.pace, 1)
        prow.addWidget(self.pace_lab)
        prow.addSpacing(14)
        prow.addWidget(_label("Natural delivery", "sub"))
        self.natural = QSlider(Qt.Horizontal)
        self.natural.setRange(0, 100)
        self.natural.setValue(70)
        self.natural.setToolTip("Human pauses after full stops, ellipses and dashes, a rise-and-fall in pitch "
                                "(questions lift, endings settle) and a little pace variation. 0 = flat read.")
        self.nat_lab = _label("70 %", "time")
        self.natural.valueChanged.connect(lambda x: self.nat_lab.setText(f"{x} %"))
        prow.addWidget(self.natural, 1)
        prow.addWidget(self.nat_lab)
        self.breaths = QCheckBox("Breaths")
        self.breaths.setChecked(True)
        self.breaths.setToolTip("Soft breaths before a new thought, as a narrator takes them")
        prow.addWidget(self.breaths)
        v.addLayout(prow)
        v.addWidget(_label("LANES — MUSIC, BEATS AND SFX (EACH ONE CHANGEABLE LATER)", "kicker"))
        seg = QFrame()
        seg.setObjectName("segBar")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        self.music_mode = QButtonGroup(self)
        for i, name in enumerate(["Compose a bed", "Use my track", "From my songs"]):
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            self.music_mode.addButton(b, i)
            sl.addWidget(b)
        self.music_mode.button(0).setChecked(True)
        self.music_mode.idClicked.connect(self.on_music_mode)
        v.addWidget(seg)
        mrow = QHBoxLayout()
        self.mood = QComboBox()
        from .beds import MOODS

        self.mood.addItem("Match the style", "")
        for m in MOODS:
            self.mood.addItem(m, m)
        mrow.addWidget(self.mood, 1)
        self.track = QLineEdit()
        self.track.setPlaceholderText("Choose a music file…")
        self.track.setReadOnly(True)
        mrow.addWidget(self.track, 1)
        self.pick = QPushButton("Choose…")
        self.pick.clicked.connect(self.choose_track)
        mrow.addWidget(self.pick)
        self.songs = QComboBox()
        mrow.addWidget(self.songs, 1)
        v.addLayout(mrow)
        lrow = QHBoxLayout()
        lrow.addWidget(_label("Music under the voice", "sub"))
        self.level = QSlider(Qt.Horizontal)
        self.level.setRange(-32, -10)
        self.level.setValue(-20)
        self.level_lab = _label("−20 dB", "time")
        self.level.valueChanged.connect(lambda x: self.level_lab.setText(f"{x} dB".replace("-", "−")))
        lrow.addWidget(self.level, 1)
        lrow.addWidget(self.level_lab)
        v.addLayout(lrow)
        brow = QHBoxLayout()
        brow.addWidget(_label("Beats", "sub"))
        self.beats = QComboBox()
        from .beats import PACKS, STYLES

        self.beats.addItem("No beats", "")
        for k, st in STYLES.items():
            self.beats.addItem(f"{k} · {st['bpm']} BPM", k)
        brow.addWidget(self.beats, 1)
        brow.addWidget(_label("SFX", "sub"))
        self.sfx = QComboBox()
        self.sfx.addItem("No effects", "")
        for k in PACKS:
            self.sfx.addItem(k, k)
        brow.addWidget(self.sfx, 1)
        v.addLayout(brow)
        v.addWidget(_label("Voice, music, beats and effects are made as separate lanes — change, mute or replace any "
                           "one without touching the others.", "hint", wrap=True))
        v.addStretch()
        sc.setWidget(inner)
        outer.addWidget(sc, 1)
        self.go = QPushButton("   Create voiceover")
        self.go.setObjectName("start")
        self.go.setCursor(Qt.PointingHandCursor)
        self.go.setIcon(th.icon("mic_on", "#FFFFFF", 20, weight="fill"))
        self.go.clicked.connect(self.create)
        outer.addWidget(self.go)
        self.on_music_mode(0)
        return c

    # ------------------------------------------------------------ right: results + lanes
    def _results(self):
        c = _card()
        c.setFixedWidth(460)
        outer = QVBoxLayout(c)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(18, 18, 18, 18)
        v.setSpacing(12)
        v.addWidget(_label("Your voiceover", "h2"))
        self.out_voice = OutputCard("Voice only", "mic_on", 0)
        self.out_music = OutputCard("Full mix", "music", 1)
        v.addWidget(self.out_voice)
        v.addWidget(self.out_music)
        self.status = _label("Write a script, pick a voice and a style, then Create.", "hint", wrap=True)
        v.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        head = QHBoxLayout()
        head.addWidget(_label("LANES", "kicker"))
        head.addStretch()
        self.zip_btn = QPushButton("⬇  Stems (ZIP)")
        self.zip_btn.setObjectName("dl")
        self.zip_btn.clicked.connect(self.save_stems)
        head.addWidget(self.zip_btn)
        self.remix_btn = QPushButton("Remix")
        self.remix_btn.setObjectName("primary")
        self.remix_btn.clicked.connect(self.remix)
        head.addWidget(self.remix_btn)
        v.addLayout(head)
        self.lanes_box = QVBoxLayout()
        self.lanes_box.setSpacing(8)
        v.addLayout(self.lanes_box)
        self.sess = None
        self.paint_lanes()
        v.addWidget(_label("RECENT", "kicker"))
        self.recent = QVBoxLayout()
        self.recent.setSpacing(6)
        v.addLayout(self.recent)
        v.addStretch()
        sc.setWidget(inner)
        outer.addWidget(sc)
        from PySide6.QtCore import QTimer

        self.remix_timer = QTimer(self)
        self.remix_timer.setSingleShot(True)
        self.remix_timer.setInterval(700)
        self.remix_timer.timeout.connect(self.remix)
        return c

    # ------------------------------------------------------------ data
    def refresh(self):
        self.fill_voices()
        self.fill_styles()
        self.fill_songs()
        self.fill_recent()
        self.count()
        if self.sess is None:     # reopen the latest lane session
            root = Path(self.w.s.output_dir) / "Voiceovers"
            latest = sorted(root.glob("*/session.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:1]
            if latest:
                self.load_session(latest[0].parent)

    def fill_voices(self):
        from . import tts

        lang = self.lang.currentData() or "en"
        cur = self.voice.currentData()
        self.voice.clear()
        try:
            vs = tts.voices_for(lang)
        except Exception:
            vs = []
        try:
            from .characters import all_characters

            for ch in all_characters():
                if ch.voice:
                    self.voice.addItem(f"◆ {ch.name} · {ch.gender}, {ch.country} · character", f"char:{ch.id}")
        except Exception:  # noqa: BLE001
            pass
        vs = sorted(vs, key=lambda x: 0 if x.engine == "hd" else 1)     # 3.11: the natural voices first
        for x in vs:
            tag = {"my": "your voice", "cb": "expressive", "az": "Azure", "el": "ElevenLabs", "hd": "HD"}.get(
                x.engine, "studio")
            self.voice.addItem(f"{x.name} · {x.gender} · {tag}", x.id)
        if cur:
            i = self.voice.findData(cur)
            if i >= 0:
                self.voice.setCurrentIndex(i)
        elif vs and vs[0].engine == "hd":
            self.voice.setCurrentIndex(self.voice.findData(vs[0].id))
        try:
            self.fill_delivery()
        except Exception:  # noqa: BLE001
            pass
        if not vs:
            self.voice.addItem("No voices for this language yet — download a voice pack in Voice Studio", "")
        try:
            self.paint_hd()
        except Exception:  # noqa: BLE001 - never block the page over the HD-voice status line
            pass

    def fill_styles(self):
        from .voiceover import styles

        while self.style_grid.count():
            it = self.style_grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.style_group = QButtonGroup(self)
        cur = getattr(self, "style_name", "Warm narrator")
        for i, s in enumerate(styles()):
            b = QPushButton(s.name.replace("&", "&&") + ("  ✦" if s.reference else ""))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setToolTip(s.about)
            b.setChecked(s.name == cur)
            b.clicked.connect(lambda _=False, s=s: self.pick_style(s))
            self.style_group.addButton(b)
            self.style_grid.addWidget(b, i // 4, i % 4)
        self.pick_style(next((s for s in styles() if s.name == cur), styles()[0]))

    def pick_style(self, s):
        self.style_name = s.name
        self.style_about.setText(f"{s.about}  ·  pace {s.speed:.2f}×, {s.emotion}, {s.fx}" if s.about else s.fx)

    def fill_songs(self):
        from .music_studio import load_history

        self.songs.clear()
        for it in load_history(self.w.s.output_dir):
            f = (it.get("files") or {}).get("wav")
            if f and Path(f).exists():
                self.songs.addItem(f"{it.get('title', 'Song')} — take {it.get('take', 1)}", f)
        if not self.songs.count():
            self.songs.addItem("No songs yet — make one in Music", "")

    def fill_recent(self):
        from .library import creator

        while self.recent.count():
            it = self.recent.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        items = creator(Path(self.w.s.output_dir))[:5]
        from .gui_shell import ItemRow

        for it in items:
            self.recent.addWidget(ItemRow(it, lambda x: Media.get().load(x.play, x.title, x.sub)))
        if not items:
            self.recent.addWidget(_label("Nothing yet.", "hint"))

    def count(self):
        words = len(self.script.toPlainText().split())
        self.counter.setText(f"{words} words · ~{fmt(int(words / 2.5 * 1000))}" if words else "")

    def on_music_mode(self, i: int):
        self.mood.setVisible(i == 0)
        self.track.setVisible(i == 1)
        self.pick.setVisible(i == 1)
        self.songs.setVisible(i == 2)

    def choose_track(self):
        p, _ = QFileDialog.getOpenFileName(self, "Music for the voiceover", str(Path.home() / "Music"),
                                           "Audio (*.mp3 *.wav *.m4a *.aac *.flac *.ogg)")
        if p:
            self.track.setText(p)

    def learn(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Reference voiceovers (one style each)", str(Path.home()),
                                                "Audio or video (*.mp3 *.wav *.m4a *.aac *.flac *.mp4 *.mov)")
        if not paths:
            return
        from .voiceover import learn_style

        made = []
        for p in paths:
            name, ok = QInputDialog.getText(self, "Name this style", f"Style name for {Path(p).name}:",
                                            text=Path(p).stem[:40])
            if not ok:
                continue
            try:
                made.append(learn_style(p, name.strip() or Path(p).stem))
            except Exception as exc:
                QMessageBox.warning(self, "Could not learn the style", f"{Path(p).name}: {exc}")
        if made:
            self.style_name = made[-1].name
            self.fill_styles()
            self.status.setText("Learned: " + ", ".join(s.name for s in made) + " — marked ✦.")
            self.log.emit("Voiceover styles learned: " + ", ".join(s.name for s in made))

    # ------------------------------------------------------------ create
    def create(self):
        if self.thread and self.thread.isRunning():
            return
        from .voiceover import Request, create

        script = self.script.toPlainText().strip()
        if not script:
            QMessageBox.information(self, "Script", "Write or paste the script first.")
            return
        if not self.voice.currentData():
            QMessageBox.information(self, "Voice", "No voice is available for this language yet.")
            return
        mode = self.music_mode.checkedId()
        mfile = self.track.text() if mode == 1 else (self.songs.currentData() or "") if mode == 2 else ""
        if mode in (1, 2) and not mfile:
            QMessageBox.information(self, "Music", "Choose the music first (or pick Compose a bed).")
            return
        req = Request(script=script, title=self.title.text().strip() or script.split("\n")[0][:40],
                      lang=self.lang.currentData(), voice=self.voice.currentData(),
                      voice_name=self.voice.currentText().split(" · ")[0], style=self.style_name,
                      pace=self.pace.value() / 100, music="file" if mfile else "generate", music_file=mfile,
                      mood=self.mood.currentData() or "", music_level=float(self.level.value()),
                      beats=self.beats.currentData() or "", sfx=self.sfx.currentData() or "",
                      natural=self.natural.value() / 100, breaths=self.breaths.isChecked(),
                      delivery=self.delivery.currentData() or "", flow=self.flow.isChecked())
        out = self.w.s.output_dir
        from . import qt_workers
        from .gui_shell import track

        self.go.setEnabled(False)
        self.bar.setVisible(True)
        self.worker = _Job(lambda p: create(req, out, p))
        qt_workers.connect_main(self.worker.progress, self.on_progress)
        qt_workers.connect_main(self.worker.done, self.on_done)
        track(self.w, self.worker, f"Voiceover: {req.title}")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])

    def on_progress(self, f, m):
        self.bar.setValue(int(1000 * max(0.0, min(1.0, f))))
        self.status.setText(m)

    def on_done(self, res, err):
        self.go.setEnabled(True)
        self.bar.setVisible(False)
        if err:
            self.status.setText("Could not make the voiceover — " + err)
            QMessageBox.warning(self, "Voiceover", err)
            return
        secs = float(res.get("duration") or 0)
        self.out_voice.set({"MP3": res.get("voice_mp3", ""), "WAV": res.get("voice_wav", "")}, secs, res.get("style", ""))
        self.out_music.set({"MP3": res.get("music_mp3", ""), "WAV": res.get("music_wav", "")}, secs + 3,
                           "every lane mixed")
        self.load_session(Path(res["folder"]))
        self.status.setText("Ready — play either version below, or download it.")
        self.fill_recent()
        self.log.emit(f"Voiceover ready: {res.get('folder')}")
        self.out_music.on_play()

    def edit_pronunciations(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        from .voiceover import pronunciations, save_pronunciations

        dlg = QDialog(self)
        dlg.setWindowTitle("Pronunciations")
        lay = QVBoxLayout(dlg)
        lay.addWidget(_label("One per line:  word = how to say it   (e.g.  DDL = D D L,  Rakschit = Rak-shit)", "hint",
                             wrap=True))
        ed = QPlainTextEdit("\n".join(f"{k} = {v}" for k, v in pronunciations().items()))
        ed.setMinimumSize(420, 260)
        lay.addWidget(ed)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QDialog.Accepted:
            d = {}
            for ln in ed.toPlainText().splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    d[k.strip()] = v.strip()
            save_pronunciations(d)
            self.status.setText(f"{len(d)} pronunciation(s) saved — used in every voiceover.")

    # ------------------------------------------------------------ 3.8: lanes
    def _bg(self, fn, then, title: str = ""):
        """Run fn(progress) off the UI thread, then then(result) on it."""
        if getattr(self, "lthread", None) and self.lthread.isRunning():
            self.status.setText("Still working on the last change…")
            return
        from .gui_shell import track

        self.bar.setVisible(True)
        self.lworker = _Job(fn)
        qt_workers.connect_main(self.lworker.progress, self.on_progress)

        def done(res, err):
            self.bar.setVisible(False)
            if err:
                self.status.setText(err)
                QMessageBox.warning(self, "Voiceover", err)
                return
            then(res)
        qt_workers.connect_main(self.lworker.done, done)
        if title:
            track(self.w, self.lworker, title)
        self.lthread = qt_workers.start(self.lworker, self.lworker.run, [self.lworker.done])

    def load_session(self, folder: Path):
        from .mixer import Session

        try:
            self.sess = Session.load(folder)
        except (OSError, ValueError, TypeError):
            self.sess = None
        self.paint_lanes()

    def paint_lanes(self):
        while self.lanes_box.count():
            it = self.lanes_box.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.deleteLater()
            elif it.layout():
                while it.layout().count():
                    x = it.layout().takeAt(0)
                    if x.widget():
                        x.widget().hide()
                        x.widget().deleteLater()
        s = self.sess
        self.zip_btn.setEnabled(bool(s and s.lanes))
        self.remix_btn.setEnabled(bool(s and s.lanes))
        if not s:
            self.lanes_box.addWidget(_label("After you create a voiceover, its lanes appear here: Voice, Music, "
                                            "Beats and SFX — each with its own level, mute and replace.", "hint",
                                            wrap=True))
            return
        for i, ln in enumerate(s.lanes):
            self.lanes_box.addWidget(LaneRow(self, ln, i))
        missing = [k for k in ("music", "beats", "sfx") if not s.lane(k)]
        if missing:
            row = QHBoxLayout()
            for k in missing:
                b = QPushButton(f"+  {k.upper() if k == 'sfx' else k.title()}")
                b.setObjectName("ghost")
                b.clicked.connect(lambda _=False, k=k, b=b: self.lane_menu(k, b))
                row.addWidget(b)
            row.addStretch()
            self.lanes_box.addLayout(row)

    def lane_menu(self, kind: str, anchor):
        from PySide6.QtWidgets import QMenu

        from .beats import PACKS, STYLES
        from .beds import MOODS
        from .voiceover import lane_seconds, make_beats_lane, make_music_lane, make_sfx_lane

        s = self.sess
        m = QMenu(anchor)
        if kind == "music":
            sub = m.addMenu("Compose a new bed")
            for mood in MOODS:
                sub.addAction(mood, lambda mood=mood: self._bg(
                    lambda p: make_music_lane(s, mood, lane_seconds(s), seed=_seed()), self.lane_changed))
            m.addAction("Use a music file…", lambda: self.lane_file("music"))
            songs = m.addMenu("From my songs")
            for i in range(self.songs.count()):
                f = self.songs.itemData(i)
                if f:
                    songs.addAction(self.songs.itemText(i), lambda f=f, t=self.songs.itemText(i): (
                        s.set_lane("music", f, "Song · " + t), self.lane_changed()))
        elif kind == "beats":
            sub = m.addMenu("Style")
            for k, st in STYLES.items():
                sub.addAction(f"{k} · {st['bpm']} BPM", lambda k=k: self._bg(
                    lambda p: make_beats_lane(s, k, lane_seconds(s), seed=_seed()), self.lane_changed))
            m.addAction("Use a beat / loop file…", lambda: self.lane_file("beats"))
        elif kind == "sfx":
            sub = m.addMenu("Effects pack (placed around the voice)")
            for k in PACKS:
                sub.addAction(k, lambda k=k: self._bg(lambda p: make_sfx_lane(s, k), self.lane_changed))
            m.addAction("Use an SFX file…", lambda: self.lane_file("sfx"))
        elif kind == "voice":
            m.addAction("Use a recording instead…", lambda: self.lane_file("voice"))
        ln = s.lane(kind) if s else None
        if ln:
            m.addSeparator()
            m.addAction("Start 0.5 s later", lambda: self.nudge(kind, 0.5))
            m.addAction("Start 0.5 s earlier", lambda: self.nudge(kind, -0.5))
            if kind != "voice":
                a = m.addAction("Dip under the voice")
                a.setCheckable(True)
                a.setChecked(ln.duck)
                a.toggled.connect(lambda on: (setattr(ln, "duck", on), self.lane_changed()))
                m.addAction("Remove this lane", lambda: (s.remove(kind), self.lane_changed()))
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def lane_file(self, kind: str):
        p, _ = QFileDialog.getOpenFileName(self, f"File for the {kind} lane", str(Path.home()),
                                           "Audio or video (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.mp4 *.mov)")
        if p:
            self.set_lane_file(kind, p)

    def set_lane_file(self, kind: str, path: str):
        """Put any file into a lane (also used by Extract Audio). Creates a session when there is none."""
        if not self.sess:
            from datetime import datetime

            from .mixer import Session

            folder = Path(self.w.s.output_dir) / "Voiceovers" / (datetime.now().strftime("%Y%m%d-%H%M%S") + " Lanes")
            self.sess = Session(str(folder), self.title.text().strip() or "Voiceover")
            self.sess.save()
        self.sess.set_lane(kind, path, "File · " + Path(path).name)
        self.lane_changed()

    def nudge(self, kind: str, dt: float):
        ln = self.sess.lane(kind)
        ln.offset = round(ln.offset + dt, 2)
        self.lane_changed()

    def lane_changed(self, *_):
        if self.sess:
            self.sess.save()
        self.paint_lanes()
        self.remix()

    def schedule_remix(self):
        self.remix_timer.start()

    def remix(self):
        from . import mixer

        s = self.sess
        if not s or not s.lanes:
            return

        def then(res):
            if s.lane("voice"):
                vf = s.lane("voice").file
                self.out_voice.set({"WAV": vf, "MP3": vf if vf.endswith(".mp3") else
                                    str(Path(vf).with_suffix(".mp3")) if Path(vf).with_suffix(".mp3").exists() else ""},
                                   res["duration"] - s.tail)
            self.out_music.set({"MP3": res.get("mix_mp3", ""), "WAV": res.get("mix_wav", "")}, res["duration"],
                               " · ".join(mixer.LABEL[x.kind] for x in s.lanes if not x.mute))
            self.status.setText("Remixed — play the full mix, or download it.")
        self._bg(lambda p: mixer.render(s, p), then)

    def save_stems(self):
        from .mixer import stems_zip

        if self.sess:
            save_copy(self, str(stems_zip(self.sess)))

    # ------------------------------------------------------------ 3.8: HD voices
    def paint_hd(self):
        from . import hdvoice

        ok = hdvoice.ready()
        self.hd_btn.setText("  HD voices ✓" if ok else "  Get HD voices…")
        self.design_btn.setVisible(hdvoice.engine_available("qwen-design"))
        self.design_btn.setEnabled(True)
        self.hd_note.setText("" if ok else "The stock voices are quick but sound read-aloud. For a human-sounding "
                                           "voiceover get the HD voices (one-time download, runs on this computer).")

    def get_hd(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        from . import hdvoice

        dlg = QDialog(self)
        dlg.setWindowTitle("HD voices")
        lay = QVBoxLayout(dlg)
        lay.addWidget(_label("HD voices", "h2"))
        mac = hdvoice.backend() == "mlx"
        lay.addWidget(_label(
            "Runs on the Mac's GPU (Apple Silicon). Pick what to download:" if mac else
            "Runs with PyTorch on this PC — slow on a CPU; a Cloud GPU (Settings) makes long scripts quick. "
            "Pick what to download:", "hint", wrap=True))
        from PySide6.QtWidgets import QCheckBox

        about = {"fish": "the most natural and expressive; clones any consented voice; 80+ languages incl. Hindi; "
                         "understands acting tags like [whisper] [laughing] [excited]",
                 "qwen-custom": "9 premium voices that take an acting note per line; 10 languages",
                 "qwen-design": "describe a voice in words and it is created for you",
                 "qwen-base": "clones a consented voice from a few seconds"}
        boxes = {}
        for k, e in hdvoice.ENGINES.items():
            if not hdvoice.engine_available(k):
                continue
            b = QCheckBox(f"{e['label']} — {e['gb']:.1f} GB" + ("  ✓ installed" if hdvoice.model_ready(k) else ""))
            b.setChecked(k in ("qwen-custom",) or hdvoice.model_ready(k))
            lay.addWidget(b)
            lay.addWidget(_label(f"{about[k]} · {e['licence']}", "hint", wrap=True))
            boxes[k] = b
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Download")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        keys = tuple(k for k, b in boxes.items() if b.isChecked())
        if not keys:
            return
        self._bg(lambda p: hdvoice.install(keys, p), lambda _r: (self.fill_voices(),
                 self.status.setText("HD voices ready — they are at the top of the voice list.")),
                 "Downloading HD voices")

    def design_voice(self, preset: dict | None = None):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout

        from . import hdvoice

        dlg = QDialog(self)
        dlg.setWindowTitle("Design a voice")
        f = QFormLayout(dlg)
        name = QLineEdit()
        name.setPlaceholderText("e.g. Brand narrator")
        desc = QPlainTextEdit()
        desc.setPlaceholderText("Describe the voice: “A warm, mature Indian-English male voice, low pitch, calm and "
                                "confident, like a premium car advert, slight smile.”")
        desc.setFixedHeight(110)
        gender = QComboBox()
        gender.addItems(["female", "male"])
        lang = QComboBox()
        from .translate import LANG_NAMES

        for code in hdvoice.QWEN_LANGS:
            lang.addItem(LANG_NAMES.get(code, code), code)
        if preset:
            name.setText(preset.get("name", ""))
            desc.setPlainText(preset.get("description", ""))
            gender.setCurrentText(preset.get("gender", "male"))
            i = lang.findData(preset.get("language", ""))
            if i >= 0:
                lang.setCurrentIndex(i)
        f.addRow("Name", name)
        f.addRow("Description", desc)
        f.addRow("Gender", gender)
        f.addRow("Language", lang)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create voice")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted or not desc.toPlainText().strip():
            return
        n, d_, g, lg = name.text().strip() or "My designed voice", desc.toPlainText().strip(), gender.currentText(), \
            lang.currentData()

        def then(dv):
            self.fill_voices()
            Media.get().load(str(dv.ref_wav), dv.name, "Designed voice")
            self.status.setText(f"“{dv.name}” is ready — it is in the voice list (HD).")
        self._bg(lambda p: hdvoice.design(n, d_, lg, g, p), then, f"Designing voice: {n}")


    # ------------------------------------------------------------ 3.11 delivery styles
    def fill_delivery(self):
        from . import prosody

        cur = self.delivery.currentData()
        self.delivery.blockSignals(True)
        self.delivery.clear()
        self.delivery.addItem("Natural (no delivery style)", "")
        for st in prosody.all_styles():
            self.delivery.addItem(("" if st.builtin else "✦ ") + st.name, st.id)
        i = self.delivery.findData(cur) if cur else 0
        self.delivery.setCurrentIndex(max(0, i))
        self.delivery.blockSignals(False)
        self._delivery_about()

    def _delivery_preset(self) -> dict:
        from . import prosody

        st = prosody.get(self.delivery.currentData() or "")
        if not st or not st.voice_hint:
            return {}
        g = "female" if "female" in st.voice_hint.lower() else "male"
        return {"name": st.name.split(" — ")[0], "description": st.voice_hint + ". " + st.instruct,
                "gender": g, "language": st.language or (self.lang.currentData() or "en")}

    def _delivery_about(self, *_):
        from . import hdvoice, prosody

        st = prosody.get(self.delivery.currentData() or "")
        try:
            self.match_btn.setVisible(bool(st and st.voice_hint) and hdvoice.engine_available("qwen-design"))
        except Exception:  # noqa: BLE001
            self.match_btn.setVisible(False)
        if not st:
            self.delivery_about.setText("")
            return
        self.delivery_about.setText(f"{st.rate:.1f} syllables/s · pauses ~{st.pause_med:.2f}–{st.pause_long:.2f} s · "
                                    f"melody {st.f0_range:.0f} semitones — {st.description}")

    def learn_delivery(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit

        from . import prosody

        p, _ = QFileDialog.getOpenFileName(self, "A recording to learn the delivery from", str(Path.home()),
                                           "Audio or video (*.mp3 *.wav *.m4a *.aac *.flac *.mp4 *.mov)")
        if not p:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Learn a delivery")
        f = QFormLayout(dlg)
        name = QLineEdit(Path(p).stem[:40])
        f.addRow("Name", name)
        f.addRow(_label("VERBATIM measures only the pace, pauses, melody and dynamics — about a dozen numbers. "
                        "It does not copy or store the voice.", "hint", wrap=True))
        rights = QCheckBox("I have the right to use this recording as a reference (my own, my team's, or licensed)")
        f.addRow(rights)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        if not rights.isChecked():
            QMessageBox.information(self, "Learn a delivery", "Tick the rights box to learn from this recording.")
            return
        self.status.setText("Learning the delivery (removing music, measuring)…")
        QApplication.processEvents()
        try:
            st = prosody.learn(p, name.text().strip() or Path(p).stem)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Learn a delivery", str(exc))
            return
        self.fill_delivery()
        self.delivery.setCurrentIndex(self.delivery.findData(st.id))
        self.status.setText(f"Learned the delivery “{st.name}”.")


def _seed() -> int:
    import random

    return random.randint(1, 99999)


class LaneRow(QFrame):
    """One lane: tag · what it is · play solo · mute · level · change ▾ · ⬇ stem."""

    def __init__(self, page, ln, i: int):
        super().__init__()
        from .mixer import LABEL

        self.page, self.ln = page, ln
        self.setObjectName("lane")
        self.setProperty("muted", "true" if ln.mute else "false")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        tag = _label(LABEL.get(ln.kind, ln.kind).upper(), "laneTag")
        tag.setFixedWidth(46)
        top.addWidget(tag)
        src = _label(ln.source or Path(ln.file).name, "hint")
        src.setToolTip(ln.file)
        top.addWidget(src, 1)
        play = QPushButton()
        play.setObjectName("iconBtn")
        play.setToolTip("Play this lane alone")
        play.setIcon(th.icon("headphones", _t()["sub"], 16))
        play.clicked.connect(self.solo)
        top.addWidget(play)
        self.mute = QPushButton()
        self.mute.setObjectName("iconBtn")
        self.mute.setCheckable(True)
        self.mute.setChecked(ln.mute)
        self.mute.setToolTip("Mute this lane in the mix")
        self.mute.setIcon(th.icon("speaker" if not ln.mute else "x", _t()["sub"], 16))
        self.mute.toggled.connect(self.on_mute)
        top.addWidget(self.mute)
        ch = QPushButton("Change ▾")
        ch.setObjectName("link")
        ch.clicked.connect(lambda: page.lane_menu(ln.kind, ch))
        top.addWidget(ch)
        dl = QPushButton("⬇")
        dl.setObjectName("dl")
        dl.setToolTip("Download this lane (as it sits in the mix)")
        dl.clicked.connect(self.save)
        top.addWidget(dl)
        v.addLayout(top)
        row = QHBoxLayout()
        self.gain = QSlider(Qt.Horizontal)
        self.gain.setRange(-30, 6)
        self.gain.setValue(int(round(ln.gain_db)))
        self.val = _label(self._db(ln.gain_db), "time")
        self.gain.valueChanged.connect(self.on_gain)
        row.addWidget(self.gain, 1)
        row.addWidget(self.val)
        if ln.offset:
            row.addWidget(_label(f"{ln.offset:+.1f} s", "hint"))
        v.addLayout(row)

    @staticmethod
    def _db(x: float) -> str:
        return f"{x:+.0f} dB".replace("-", "−")

    def on_gain(self, x: int):
        self.ln.gain_db = float(x)
        self.val.setText(self._db(x))
        self.page.schedule_remix()

    def on_mute(self, on: bool):
        self.ln.mute = on
        self.mute.setIcon(th.icon("x" if on else "speaker", _t()["sub"], 16))
        self.page.schedule_remix()

    def solo(self):
        stem = Path(self.page.sess.folder) / f"stem — {self.ln.kind}.wav"
        Media.get().load(str(stem if stem.exists() else self.ln.file), self.ln.kind.title() + " lane",
                         self.page.sess.title)

    def save(self):
        stem = Path(self.page.sess.folder) / f"stem — {self.ln.kind}.wav"
        save_copy(self, str(stem if stem.exists() else self.ln.file))
