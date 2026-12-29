# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voiceover Studio (3.9): its own tabs — Create · Dialogue · Characters · Learn a voice · Coming next.

Learned from the public product designs of ElevenLabs (Text to Speech, Text to Dialogue, Voice Library, Voice
Design, Instant Voice Clone, pronunciation dictionaries, v3 audio tags) and Suno (Voices/Personas, My Taste,
Studio lanes). No proprietary code or models are used.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QRadioButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import qt_workers
from . import ui_theme as th
from .gui_player import Cover, Media
from .gui_voiceover import OutputCard, VoiceoverCreator, _card, _Job, _label, _t

TABS = ["Create", "Dialogue", "Characters", "Learn a voice", "Coming next"]


def _voice_items(combo: QComboBox, lang: str, gender: str = ""):
    """Characters first, then every voice that speaks `lang`."""
    from . import tts
    from .characters import all_characters

    combo.clear()
    for ch in all_characters():
        if ch.voice and (not gender or ch.gender == gender):
            combo.addItem(f"◆ {ch.name} · {ch.gender}, {ch.country}", f"char:{ch.id}")
    try:
        vs = tts.voices_for(lang)
    except Exception:  # noqa: BLE001
        vs = []
    for v in vs:
        if gender and v.gender != gender:
            continue
        tag = {"my": "your voice", "cb": "expressive", "hd": "HD", "az": "Azure", "el": "ElevenLabs"}.get(v.engine,
                                                                                                         "studio")
        combo.addItem(f"{v.name} · {v.gender} · {tag}", v.id)


def _gender_of(voice: str) -> str:
    from . import tts
    from .characters import get

    if voice.startswith("char:"):
        ch = get(voice[5:])
        return ch.gender if ch else ""
    v = tts.VOICES.get(voice)
    return v.gender if v else ""


class VoiceoverStudio(QWidget):
    log = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.w = window
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        bar = QFrame()
        bar.setObjectName("segBarSmall")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(4, 4, 4, 4)
        bl.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, name in enumerate(TABS):
            b = QPushButton(name)
            b.setObjectName("segSmall")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            bl.addWidget(b)
        bl.addStretch()
        self.group.idClicked.connect(self.show_tab)
        v.addWidget(bar)
        self.stack = QStackedWidget()
        self.create = VoiceoverCreator(window)
        self.create.log.connect(self.log)
        self.dialogue = DialogueTab(self)
        self.chars = CharactersTab(self)
        self.learnv = LearnVoiceTab(self)
        for wdg in (self.create, self.dialogue, self.chars, self.learnv, ComingNext()):
            self.stack.addWidget(wdg)
        v.addWidget(self.stack, 1)
        self.group.button(0).setChecked(True)

    # Window and Extract Audio talk to the Create tab through these
    def refresh(self):
        i = self.stack.currentIndex()
        if i == 0:
            self.create.refresh()
        elif i == 1:
            self.dialogue.refresh()
        elif i == 2:
            self.chars.refresh()
        elif i == 3:
            self.learnv.refresh()

    def set_lane_file(self, kind: str, path: str):
        self.show_tab(0)
        self.create.set_lane_file(kind, path)

    def __getattr__(self, name):          # older code paths: self.vo.<creator attribute>
        if name in ("create", "stack", "group", "dialogue", "chars", "learnv", "w"):
            raise AttributeError(name)
        return getattr(self.create, name)

    def show_tab(self, i: int):
        self.group.button(i).setChecked(True)
        self.stack.setCurrentIndex(i)
        try:
            self.refresh()
        except Exception as exc:  # noqa: BLE001
            self.log.emit(f"Voiceover: {exc}")

    def use_character(self, cid: str):
        self.show_tab(0)
        i = self.create.voice.findData(f"char:{cid}")
        if i >= 0:
            self.create.voice.setCurrentIndex(i)


# ====================================================================== Dialogue
class DialogueTab(QWidget):
    """Text-to-dialogue: several characters, male and female, in one take — each line its own voice."""

    def __init__(self, studio: VoiceoverStudio):
        super().__init__()
        self.st = studio
        self.thread = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        left = _card()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(18, 16, 18, 16)
        lv.setSpacing(10)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Title — e.g. “Diwali radio spot, two voices”")
        lv.addWidget(self.title)
        self.script = QPlainTextEdit()
        self.script.setObjectName("script")
        self.script.setPlaceholderText("Write it like a play — one line per turn:\n\nRiya: Have you heard? The lights "
                                       "are back on the whole street!\nArjun: [excited] Finally! Since when?\nRiya: "
                                       "[warm] Since this morning. Tata Power fixed it overnight.\n\nAny name works. "
                                       "Start a line with [whisper], [excited], [sad], [calm]… to direct it.")
        self.script.textChanged.connect(self.detect)
        lv.addWidget(self.script, 1)
        row = QHBoxLayout()
        row.addWidget(_label("Language", "sub"))
        self.lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko", "ta", "te", "mr", "gu", "bn"):
            self.lang.addItem(LANG_NAMES.get(code, code), code)
        self.lang.currentIndexChanged.connect(self.detect)
        row.addWidget(self.lang)
        row.addWidget(_label("Music", "sub"))
        self.mood = QComboBox()
        from .beats import PACKS, STYLES
        from .beds import MOODS

        self.mood.addItem("No music", "")
        for m in MOODS:
            self.mood.addItem(m, m)
        row.addWidget(self.mood, 1)
        self.beats = QComboBox()
        self.beats.addItem("No beats", "")
        for k in STYLES:
            self.beats.addItem(k, k)
        row.addWidget(self.beats)
        self.sfx = QComboBox()
        self.sfx.addItem("No effects", "")
        for k in PACKS:
            self.sfx.addItem(k, k)
        row.addWidget(self.sfx)
        lv.addLayout(row)
        self.go = QPushButton("   Create dialogue")
        self.go.setObjectName("start")
        self.go.setIcon(th.icon("users", "#FFFFFF", 20, weight="fill"))
        self.go.clicked.connect(self.make)
        lv.addWidget(self.go)
        h.addWidget(left, 1)
        right = _card()
        right.setFixedWidth(420)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 16, 16, 16)
        rv.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_label("Cast", "h2"))
        head.addStretch()
        auto = QPushButton("Auto-cast ♀ ♂")
        auto.setObjectName("ghost")
        auto.setToolTip("Give alternate speakers a female and a male voice")
        auto.clicked.connect(lambda: self.detect(force=True))
        head.addWidget(auto)
        rv.addLayout(head)
        self.cast_box = QFormLayout()
        self.cast_box.setVerticalSpacing(8)
        rv.addLayout(self.cast_box)
        self.cast_hint = _label("Speakers appear here as you write.", "hint", wrap=True)
        rv.addWidget(self.cast_hint)
        self.out_voice = OutputCard("Dialogue (voices only)", "users", 3)
        self.out_mix = OutputCard("Dialogue + music", "music", 4)
        rv.addWidget(self.out_voice)
        rv.addWidget(self.out_mix)
        self.mixer_btn = QPushButton("Open its lanes in Create")
        self.mixer_btn.setObjectName("link")
        self.mixer_btn.setEnabled(False)
        self.mixer_btn.clicked.connect(self.open_lanes)
        rv.addWidget(self.mixer_btn)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        rv.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        rv.addWidget(self.status)
        rv.addStretch()
        h.addWidget(right)
        self.combos: dict[str, QComboBox] = {}
        self.folder = None

    def refresh(self):
        self.detect(force=False, rebuild=True)

    def detect(self, *_a, force: bool = False, rebuild: bool = False):
        from .characters import by_name
        from .voiceover import speakers

        names = speakers(self.script.toPlainText())
        if not force and not rebuild and names == list(self.combos):
            return
        old = {n: c.currentData() for n, c in self.combos.items()}
        while self.cast_box.rowCount():
            self.cast_box.removeRow(0)
        self.combos = {}
        lang = self.lang.currentData() or "en"
        for k, n in enumerate(names):
            c = QComboBox()
            _voice_items(c, lang)
            want = None if force else old.get(n)
            ch = by_name(n)
            if not want and ch and ch.voice:
                want = f"char:{ch.id}"
            if not want:      # alternate female / male, different voices
                gender = "female" if k % 2 == 0 else "male"
                used = {x.currentData() for x in self.combos.values()}
                for i in range(c.count()):
                    d = c.itemData(i)
                    if d not in used and _gender_of(d) == gender:
                        want = d
                        break
            i = c.findData(want) if want else -1
            if i >= 0:
                c.setCurrentIndex(i)
            self.combos[n] = c
            self.cast_box.addRow(_label(n, "tileTitle"), c)
        self.cast_hint.setVisible(not names)

    def make(self):
        if self.thread and self.thread.isRunning():
            return
        from .gui_shell import track
        from .voiceover import Request, create

        script = self.script.toPlainText().strip()
        if not self.combos:
            QMessageBox.information(self, "Dialogue", "Write at least one line like “Riya: Hello”.")
            return
        cast = {n: c.currentData() for n, c in self.combos.items() if c.currentData()}
        if len(cast) < len(self.combos):
            QMessageBox.information(self, "Dialogue", "Give every speaker a voice.")
            return
        req = Request(script=script, title=self.title.text().strip() or "Dialogue", lang=self.lang.currentData(),
                      voice=next(iter(cast.values())), voice_name="Dialogue", cast=cast,
                      music="generate" if self.mood.currentData() else "none", mood=self.mood.currentData() or "",
                      beats=self.beats.currentData() or "", sfx=self.sfx.currentData() or "",
                      natural=self.st.create.natural.value() / 100 if hasattr(self.st, "create") else 0.7,
                      breaths=self.st.create.breaths.isChecked() if hasattr(self.st, "create") else True,
                      delivery=(self.st.create.delivery.currentData() or "") if hasattr(self.st, "create") else "",
                      flow=self.st.create.flow.isChecked() if hasattr(self.st, "create") else True)
        out = self.st.w.s.output_dir
        self.go.setEnabled(False)
        self.bar.setVisible(True)
        self.worker = _Job(lambda p: create(req, out, p))
        qt_workers.connect_main(self.worker.progress, lambda f, m: (self.bar.setValue(int(1000 * f)),
                                                                     self.status.setText(m)))
        qt_workers.connect_main(self.worker.done, self.done)
        track(self.st.w, self.worker, f"Dialogue: {req.title}")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])

    def done(self, res, err):
        self.go.setEnabled(True)
        self.bar.setVisible(False)
        if err:
            self.status.setText("Could not make the dialogue — " + err)
            return
        secs = float(res.get("duration") or 0)
        self.out_voice.set({"MP3": res.get("voice_mp3", ""), "WAV": res.get("voice_wav", "")}, secs, "all voices")
        self.out_mix.set({"MP3": res.get("music_mp3", ""), "WAV": res.get("music_wav", "")}, secs + 3, "every lane")
        self.folder = res.get("folder")
        self.mixer_btn.setEnabled(bool(self.folder))
        self.status.setText("Ready — play it, download it, or open its lanes to change the music.")
        (self.out_mix if res.get("music_wav") else self.out_voice).on_play()

    def open_lanes(self):
        if self.folder:
            self.st.show_tab(0)
            self.st.create.load_session(Path(self.folder))


# ====================================================================== Characters
class CharacterDialog:
    """The questions: name, gender, age, country/accent, tone, language, which voice."""

    @staticmethod
    def ask(parent, ch=None, allow_design: bool = True):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        from . import hdvoice
        from .characters import AGES, COUNTRIES, GENDERS, TONES, Character

        ch = ch or Character("", "")
        dlg = QDialog(parent)
        dlg.setWindowTitle("Character")
        f = QFormLayout(dlg)
        name = QLineEdit(ch.name)
        name.setPlaceholderText("e.g. Riya")
        gender = QComboBox()
        gender.addItems(GENDERS)
        gender.setCurrentText(ch.gender)
        age = QComboBox()
        age.addItems(AGES)
        age.setCurrentText(ch.age)
        country = QComboBox()
        country.setEditable(True)
        country.addItems(COUNTRIES)
        country.setCurrentText(ch.country)
        tone = QComboBox()
        tone.setEditable(True)
        tone.addItems(TONES)
        tone.setCurrentText(ch.tone)
        lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko", "ta", "te", "mr", "gu", "bn"):
            lang.addItem(LANG_NAMES.get(code, code), code)
        lang.setCurrentIndex(max(0, lang.findData(ch.lang)))
        voice = QComboBox()

        def fill():
            cur = voice.currentData() or ch.voice
            _voice_items(voice, lang.currentData() or "en", gender.currentText() if gender.currentText() != "neutral"
                         else "")
            for i in range(voice.count() - 1, -1, -1):        # a character cannot be performed by a character
                if str(voice.itemData(i)).startswith("char:"):
                    voice.removeItem(i)
            if allow_design and hdvoice.engine_available("qwen-design"):
                voice.insertItem(0, "✦ Design a new HD voice from these answers", "design")
            i = voice.findData(cur)
            voice.setCurrentIndex(i if i >= 0 else 0)
        gender.currentIndexChanged.connect(fill)
        lang.currentIndexChanged.connect(fill)
        fill()
        notes = QLineEdit(ch.notes)
        notes.setPlaceholderText("Anything else — e.g. “slight smile, never rushed”")
        f.addRow("Name of the character", name)
        f.addRow("Male / female", gender)
        f.addRow("Age", age)
        f.addRow("Country / accent style", country)
        f.addRow("Tone", tone)
        f.addRow("Language", lang)
        f.addRow("Voice", voice)
        f.addRow("Notes", notes)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted or not name.text().strip():
            return None
        ch.name, ch.gender, ch.age = name.text().strip(), gender.currentText(), age.currentText()
        ch.country, ch.tone, ch.lang = country.currentText().strip(), tone.currentText().strip(), lang.currentData()
        ch.notes, ch.voice = notes.text().strip(), voice.currentData() or ""
        return ch


class CharactersTab(QWidget):
    def __init__(self, studio: VoiceoverStudio):
        super().__init__()
        self.st = studio
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        c = _card()
        cv = QVBoxLayout(c)
        cv.setContentsMargins(18, 16, 18, 16)
        cv.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_label("Your characters", "h2"))
        head.addWidget(_label("Saved voices with a name and a personality — use them in any voiceover or dialogue, "
                              "again and again.", "hint"), 1)
        new = QPushButton("  New character")
        new.setObjectName("primary")
        new.setIcon(th.icon("plus", "#FFFFFF", 16))
        new.clicked.connect(self.new)
        head.addWidget(new)
        cmpv = QPushButton("Compare voices…")
        cmpv.setObjectName("ghost")
        cmpv.setToolTip("Which characters sound too alike to share a dialogue")
        cmpv.clicked.connect(self.compare_voices)
        head.addWidget(cmpv)
        learn = QPushButton("  From recordings…")
        learn.setObjectName("ghost")
        learn.setIcon(th.icon("mic_on", _t()["ink"], 16))
        learn.clicked.connect(lambda: self.st.show_tab(3))
        head.addWidget(learn)
        cv.addLayout(head)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setSpacing(12)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        sc.setWidget(inner)
        cv.addWidget(sc, 1)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        cv.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        cv.addWidget(self.status)
        v.addWidget(c)
        self.thread = None

    def refresh(self):
        from .characters import all_characters

        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        chars = all_characters()
        for i, ch in enumerate(chars):
            self.grid.addWidget(self._card(ch, i), i // 3, i % 3)
        if not chars:
            self.grid.addWidget(_label("No characters yet. Press “New character” — answer a few questions (name, "
                                       "male/female, age, country style, tone) and pick or design its voice.", "hint",
                                       wrap=True), 0, 0, 1, 3)
        self.grid.setRowStretch(len(chars) // 3 + 1, 1)

    def _card(self, ch, i):
        f = QFrame()
        f.setObjectName("card2")
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(4)
        top = QHBoxLayout()
        cov = Cover(40)
        cov.set("female" if ch.gender == "female" else "male" if ch.gender == "male" else "user", i)
        top.addWidget(cov)
        info = QVBoxLayout()
        info.setSpacing(0)
        info.addWidget(_label(ch.name, "tileTitle"))
        info.addWidget(_label(f"{ch.gender} · {ch.age} · {ch.country}", "hint"))
        top.addLayout(info, 1)
        v.addLayout(top)
        v.addWidget(_label(f"{ch.tone}" + (f" — {ch.notes}" if ch.notes else ""), "hint", wrap=True))
        v.addWidget(_label(("Voice: " + ch.voice) if ch.voice else "No voice yet", "hint"))
        row = QHBoxLayout()
        for text, fn in (("▶ Sample", lambda _=False, c=ch: self.sample(c)),
                         ("Use", lambda _=False, c=ch: self.st.use_character(c.id)),
                         ("Edit", lambda _=False, c=ch: self.edit(c)),
                         ("Delete", lambda _=False, c=ch: self.remove(c))):
            b = QPushButton(text)
            b.setObjectName("link")
            b.clicked.connect(fn)
            row.addWidget(b)
        if str(ch.voice).startswith("my:"):            # 3.12: improve a learned voice
            pb = QPushButton("Improve voice…")
            pb.setObjectName("link")
            pb.setToolTip("Samples, transcripts, quality, engine and consistency for this learned voice")
            pb.clicked.connect(lambda _=False, c=ch: self.profile(c))
            row.addWidget(pb)
        v.addLayout(row)
        return f

    def compare_voices(self):
        from PySide6.QtWidgets import QDialog, QHeaderView, QTableWidget, QTableWidgetItem

        from . import hdvoice, voicelab
        from .characters import all_characters
        from .voicequality import voice_similarities

        voices = []
        for ch in all_characters():
            ref = None
            v = str(ch.voice)
            if v.startswith(("my:", "hd:my:")):
                cv = voicelab.get("my:" + v.split("my:", 1)[1])
                ref = cv.ref_wav if cv else None
            elif v.startswith("hd:d:"):
                dv = next((x for x in hdvoice.designed() if x.slug == v[5:]), None)
                ref = dv.ref_wav if dv else None
            if ref and Path(ref).exists():
                a, sr = voicelab.read_wav(ref)
                voices.append((ch.name, a.mean(1) if a.ndim > 1 else a, sr))
        if len(voices) < 2:
            QMessageBox.information(self, "Compare voices", "Needs at least two characters with learned or designed "
                                    "voices.")
            return
        pairs = voice_similarities(voices)
        dlg = QDialog(self)
        dlg.setWindowTitle("How alike are the voices")
        dlg.resize(560, 420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(_label("Above 0.75: listeners may not tell them apart in a dialogue — give one a different "
                             "voice or delivery.", "hint", wrap=True))
        t = QTableWidget(len(pairs), 3)
        t.setHorizontalHeaderLabels(["Character", "Character", "Alike"])
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i, (a, b, s) in enumerate(pairs):
            t.setItem(i, 0, QTableWidgetItem(a))
            t.setItem(i, 1, QTableWidgetItem(b))
            t.setItem(i, 2, QTableWidgetItem(f"{s:.2f}" + ("  ⚠ too alike" if s > 0.75 else "")))
        lay.addWidget(t)
        dlg.exec()

    def profile(self, ch):
        from .gui_voiceprofile import open_profile

        open_profile(self, ch.voice)
        self.refresh()

    def new(self):
        ch = CharacterDialog.ask(self)
        if ch:
            self._save(ch)

    def edit(self, ch):
        ch = CharacterDialog.ask(self, ch)
        if ch:
            self._save(ch)

    def _save(self, ch):
        from . import characters

        if ch.voice == "design":
            from . import hdvoice

            def work(p):
                dv = hdvoice.design(ch.name, ch.describe(), ch.lang, ch.gender, p)
                ch.voice = f"hd:d:{dv.slug}"
                return characters.save(ch)
            self._run(work, f"Designing {ch.name}'s voice")
            return
        if not ch.voice:
            ch.voice = characters.suggest_voice(ch.gender, ch.lang)
        ch.sample = ""
        characters.save(ch)
        self.status.setText(f"“{ch.name}” saved — it is at the top of every voice list.")
        self.refresh()

    def remove(self, ch):
        from . import characters

        if QMessageBox.question(self, "Delete", f"Delete the character “{ch.name}”? (Its voice is kept.)") == \
                QMessageBox.Yes:
            characters.delete(ch.id)
            self.refresh()

    def sample(self, ch):
        if ch.sample and Path(ch.sample).exists():
            Media.get().load(ch.sample, ch.name, "Character sample")
            return
        from . import characters
        from .tts import Synth
        from .voicelab import write_wav

        def work(p):
            text = {"hi": f"नमस्ते, मैं {ch.name} हूँ। हर कहानी एक आवाज़ से शुरू होती है।"}.get(
                ch.lang, f"Hi, I'm {ch.name}. Every great story begins with a single voice — let me tell you yours.")
            voice, _ = characters.resolve(ch.voice)
            a = Synth(quality="studio").speak(text, ch.lang, voice, 1.0, {"emotion": "warm", "intensity": 0.6})
            out = characters.root() / f"{ch.id}-sample.wav"
            from .tts import SAMPLE_RATE

            write_wav(out, a, SAMPLE_RATE)
            ch.sample = str(out)
            characters.save(ch)
            return ch
        self._run(work, f"Sample: {ch.name}", play=True)

    def _run(self, fn, title, play=False):
        if self.thread and self.thread.isRunning():
            return
        from .gui_shell import track

        self.bar.setVisible(True)
        self.worker = _Job(fn)
        qt_workers.connect_main(self.worker.progress, lambda f, m: (self.bar.setValue(int(1000 * f)),
                                                                     self.status.setText(m)))

        def done(ch, err):
            self.bar.setVisible(False)
            if err:
                self.status.setText(err)
                return
            self.refresh()
            if play and ch and ch.sample:
                Media.get().load(ch.sample, ch.name, "Character sample")
        qt_workers.connect_main(self.worker.done, done)
        track(self.st.w, self.worker, title)
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])


# ====================================================================== Learn a voice
class LearnVoiceTab(QWidget):
    """Teach VERBATIM a voice from recordings: a few questions, consent, then it is a character you can reuse."""

    def __init__(self, studio: VoiceoverStudio):
        super().__init__()
        self.st = studio
        self.thread = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        left = _card()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(18, 16, 18, 16)
        lv.setSpacing(9)
        lv.addWidget(_label("1 · Recordings of the voice", "h3"))
        lv.addWidget(_label("10 seconds to a few minutes of clean speech. More recordings = more range. Music in the "
                            "background is removed automatically.", "hint", wrap=True))
        self.files = QListWidget()
        self.files.setMinimumHeight(110)
        lv.addWidget(self.files)
        row = QHBoxLayout()
        add = QPushButton("  Add recordings…")
        add.setObjectName("ghost")
        add.setIcon(th.icon("upload", _t()["ink"], 15))
        add.clicked.connect(self.add)
        row.addWidget(add)
        clear = QPushButton("Clear")
        clear.setObjectName("link")
        clear.clicked.connect(self.files.clear)
        row.addWidget(clear)
        row.addStretch()
        lv.addLayout(row)
        lv.addWidget(_label("2 · About the voice", "h3"))
        from .characters import AGES, COUNTRIES, TONES

        f = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Name of the character — e.g. Rakschit narrator")
        self.gender = QComboBox()
        self.gender.addItems(["male", "female", "neutral"])
        self.age = QComboBox()
        self.age.addItems(AGES)
        self.age.setCurrentText("Adult")
        self.country = QComboBox()
        self.country.setEditable(True)
        self.country.addItems(COUNTRIES)
        self.tone = QComboBox()
        self.tone.setEditable(True)
        self.tone.addItems(TONES)
        self.lang = QComboBox()
        from .translate import LANG_NAMES

        for code in ("en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko"):
            self.lang.addItem(LANG_NAMES.get(code, code), code)
        f.addRow("Name", self.name)
        f.addRow("Male / female", self.gender)
        f.addRow("Age", self.age)
        f.addRow("Country / accent style", self.country)
        f.addRow("Tone", self.tone)
        f.addRow("Language spoken", self.lang)
        lv.addLayout(f)
        lv.addStretch()
        h.addWidget(left, 1)
        right = _card()
        right.setFixedWidth(400)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 16, 16, 16)
        rv.setSpacing(9)
        rv.addWidget(_label("3 · Permission", "h3"))
        self.mine = QRadioButton("It is my own voice")
        self.other = QRadioButton("It is someone else's voice and I have their permission")
        self.mine.setChecked(True)
        rv.addWidget(self.mine)
        rv.addWidget(self.other)
        self.person = QLineEdit()
        self.person.setPlaceholderText("Whose voice is it? (full name)")
        rv.addWidget(self.person)
        frow = QHBoxLayout()
        self.form = QLineEdit()
        self.form.setReadOnly(True)
        self.form.setPlaceholderText("Signed consent form (needed for someone else)")
        frow.addWidget(self.form, 1)
        pick = QPushButton("Choose…")
        pick.clicked.connect(self.pick_form)
        frow.addWidget(pick)
        rv.addLayout(frow)
        self.confirm = QCheckBox("I may clone this voice for Infinite Story work")
        self.confirm.setToolTip("…and it will never be used to deceive anyone or to impersonate them without consent.")
        rv.addWidget(self.confirm)
        rv.addWidget(_label("Kept in the consent register (Voice Studio › Consent). Voices without a record are "
                            "refused by every engine.", "hint", wrap=True))
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        rv.addWidget(self.bar)
        self.status = _label("", "hint", wrap=True)
        rv.addWidget(self.status)
        rv.addStretch()
        self.go = QPushButton("   Learn this voice")
        self.go.setObjectName("start")
        self.go.setIcon(th.icon("sparkle", "#FFFFFF", 18, weight="fill"))
        self.go.clicked.connect(self.learn)
        rv.addWidget(self.go)
        style = QPushButton("Learn a delivery style instead (pace, pauses, warmth)…")
        style.setObjectName("link")
        style.clicked.connect(lambda: (self.st.show_tab(0), self.st.create.learn()))
        rv.addWidget(style)
        h.addWidget(right)

    def refresh(self):
        pass

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Recordings of the voice", str(Path.home()),
                                                "Audio or video (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.mp4 *.mov)")
        for p in paths:
            self.files.addItem(p)

    def pick_form(self):
        p, _ = QFileDialog.getOpenFileName(self, "Signed consent form", str(Path.home()),
                                           "PDF or image (*.pdf *.png *.jpg *.jpeg *.heic)")
        if p:
            self.form.setText(p)

    def learn(self):
        if self.thread and self.thread.isRunning():
            return
        files = [self.files.item(i).text() for i in range(self.files.count())]
        name = self.name.text().strip()
        if not files or not name:
            QMessageBox.information(self, "Learn a voice", "Add at least one recording and give the voice a name.")
            return
        if not self.confirm.isChecked():
            QMessageBox.information(self, "Learn a voice", "Tick the confirmation first.")
            return
        mine = self.mine.isChecked()
        person = self.person.text().strip() or (name if mine else "")
        if not mine and (not person or not self.form.text()):
            QMessageBox.information(self, "Learn a voice", "For someone else's voice, enter their name and attach "
                                    "their signed consent form.")
            return
        from .gui_shell import track

        answers = dict(name=name, gender=self.gender.currentText(), age=self.age.currentText(),
                       country=self.country.currentText().strip(), tone=self.tone.currentText().strip(),
                       lang=self.lang.currentData())
        form = self.form.text()

        def work(p):
            return learn_voice(files, answers, mine, person, form, p)

        self.go.setEnabled(False)
        self.bar.setVisible(True)
        self.worker = _Job(work)
        qt_workers.connect_main(self.worker.progress, lambda f, m: (self.bar.setValue(int(1000 * f)),
                                                                     self.status.setText(m)))

        def done(ch, err):
            self.go.setEnabled(True)
            self.bar.setVisible(False)
            if err:
                self.status.setText("Could not learn the voice — " + err)
                return
            self.status.setText(f"Learned. “{ch.name}” is now a character — use it in Create or Dialogue.")
            self.files.clear()
            self.st.log.emit(f"Voice learned: {ch.name} ({ch.voice})")
            self.st.show_tab(2)
        qt_workers.connect_main(self.worker.done, done)
        track(self.st.w, self.worker, f"Learning voice: {name}")
        self.thread = qt_workers.start(self.worker, self.worker.run, [self.worker.done])


def learn_voice(files: list[str], answers: dict, mine: bool, person: str, form: str = "", progress=None):
    """Consent record → Voice Lab voice (first recording; the rest kept as extra range) → character."""
    import shutil

    from . import characters, voicelab
    from .consent import ConsentRegister

    say = progress or (lambda f, m: None)
    reg = ConsentRegister()
    if mine:
        e = reg.add_declaration(person, f"{person} declares this is their own voice, recorded for VERBATIM "
                                        f"(character “{answers['name']}”).", recorded_by=person)
    else:
        e = reg.add(person, form, "Voice cloning for Infinite Story work", __import__("datetime").date.today()
                    .isoformat(), notes=f"Character {answers['name']}")
    character = f"{answers['tone']}, {answers['age'].lower()}, {answers['country']}"
    cv = voicelab.create_from_recording(files[0], answers["name"], answers["gender"], character, answers["lang"],
                                        owner=person, rights="self" if mine else "signed consent form",
                                        consent_id=e["id"], progress=lambda f, m: say(0.8 * f, m))
    for i, f in enumerate(files[1:]):           # 3.12: every recording becomes a scored sample of the voice
        say(0.8 + 0.15 * i / max(1, len(files) - 1), f"Adding recording {i + 2} of {len(files)}…")
        try:
            voicelab.add_sample(cv, f)
        except Exception:  # noqa: BLE001 — one bad file should not lose the voice
            dest = cv.folder / f"extra_{i + 1}{Path(f).suffix.lower()}"
            shutil.copy2(f, dest)
            cv.extra_refs = list(cv.extra_refs or []) + [dest.name]
            voicelab.save(cv)
    ch = characters.save(characters.Character("", answers["name"], answers["gender"], answers["age"],
                                              answers["country"], answers["tone"], answers["lang"], voice=cv.id,
                                              notes=f"Learned from {len(files)} recording(s)"))
    say(1.0, "Voice learned")
    return ch


# ====================================================================== Coming next
class ComingNext(QWidget):
    ITEMS = [
        ("Voice changer", "Speak it yourself, hear it in any character's voice — your timing and emotion kept "
                          "(speech-to-speech)."),
        ("Long-form studio", "Chapters, a voice per paragraph, regenerate one sentence at a time — audiobooks and "
                             "e-learning."),
        ("Dubbing editor", "Edit a dubbed video line by line on a timeline, with each actor's voice."),
        ("Text to sound effects", "“Door creaks open, rain outside” → a sound effect for the SFX lane."),
        ("Voice remix", "Take a character and change only its age, accent or energy with a sentence."),
        ("Professional voice clone", "Train on 30+ minutes of one speaker for a voice that holds up for hours "
                                     "(cloud GPU)."),
        ("Live voice", "Talk into the mic and hear the character in real time (for scratch reads)."),
        ("Team voice library", "Share characters and pronunciations with the whole Infinite Story team."),
    ]

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        c = _card()
        cv = QVBoxLayout(c)
        cv.setContentsMargins(18, 16, 18, 16)
        cv.addWidget(_label("Coming next in Voiceover Studio", "h2"))
        cv.addWidget(_label("Planned from studying how ElevenLabs and Suno work, built on open models that run here "
                            "or on your Cloud GPU.", "hint", wrap=True))
        g = QGridLayout()
        g.setSpacing(12)
        for i, (t, d) in enumerate(self.ITEMS):
            f = QFrame()
            f.setObjectName("card2")
            fv = QVBoxLayout(f)
            fv.setContentsMargins(14, 12, 14, 12)
            fv.addWidget(_label(t, "tileTitle"))
            fv.addWidget(_label(d, "hint", wrap=True))
            g.addWidget(f, i // 2, i % 2)
        cv.addLayout(g)
        cv.addStretch()
        v.addWidget(c)
