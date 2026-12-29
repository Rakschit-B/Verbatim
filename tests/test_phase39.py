# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.9: page switching never sticks, HD voices on the Mac code path, live call capture + re-check + final pass,
dialogue voiceovers, audio tags, pronunciations, characters, learning a voice with consent."""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
JFK = Path(__file__).parent / "data" / "jfk.flac"


def test_hd_mac_code_path(monkeypatch, tmp_path):
    from verbatim import hdvoice, platform_info

    monkeypatch.setattr(hdvoice, "backend", lambda: "mlx")
    monkeypatch.setattr(platform_info, "models_dir", lambda: tmp_path)
    for k in hdvoice.ENGINES:            # the 3.8 bug: KeyError 'mlx' froze Voiceover on every Mac
        hdvoice.engine_available(k)
    assert hdvoice.engine_available("fish") and not hdvoice.engine_available("qwen-base")
    assert hdvoice.voices("en") == []


def test_dialogue_parse_tags_and_pronunciations(monkeypatch, tmp_path):
    from verbatim import platform_info, voiceover

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    d = voiceover.parse_dialogue("Riya: Hi!\nArjun: [excited] Hello\nstill Arjun\n\nRiya: Bye")
    assert d == [("Riya", "Hi!"), ("Arjun", "[excited] Hello still Arjun"), ("Riya", "Bye")]
    assert voiceover.speakers("A: x\nB: y\nA: z") == ["A", "B"]
    voiceover.save_pronunciations({"DDL": "D D L"})
    assert voiceover.apply_pronunciations("Tata Power-DDL and ddl.") == "Tata Power-D D L and D D L."


def test_dialogue_voiceover_casts_each_speaker(monkeypatch, tmp_path):
    from verbatim import characters, platform_info, voiceover
    from verbatim.tts import SAMPLE_RATE

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    calls = []

    class Fake:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            calls.append((voice, text, (direction or {}).get("emotion")))
            return np.zeros(int(SAMPLE_RATE * 0.5), np.float32) + 0.01

    ch = characters.save(characters.Character("", "Riya", "female", voice="st:2"))
    r = voiceover.create(voiceover.Request(script="Riya: [whisper] Psst.\nArjun: What?", title="T", voice="st:6",
                                           cast={"Riya": f"char:{ch.id}", "Arjun": "st:7"}, music="none"),
                         tmp_path / "out", None, synth=Fake())
    assert calls[0] == ("st:2", "Psst.", "whisper") and calls[1][0] == "st:7"
    assert Path(r["voice_wav"]).exists()


def test_characters_store(monkeypatch, tmp_path):
    from verbatim import characters, platform_info

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    c = characters.save(characters.Character("", "Arjun Mehta", "male", "Adult", "India", "confident"))
    assert characters.get(c.id).name == "Arjun Mehta" and characters.by_name("arjun mehta")
    assert "Indian" in c.describe() or "India" in c.describe()
    assert characters.resolve(f"char:{c.id}") == ("", "")
    characters.delete(c.id)
    assert characters.all_characters() == []


def test_live_session_from_file_and_final(tmp_path, monkeypatch):
    from verbatim import live, platform_info

    root = Path(__file__).resolve().parents[1]
    bundle = Path("/home/claude/build/cache")
    if not (bundle / "models" / "sherpa").exists():
        pytest.skip("bundled Parakeet not present here")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "silero_vad.onnx").write_bytes((root / "assets" / "silero_vad.onnx").read_bytes())
    (tmp_path / "models").symlink_to(bundle / "models")
    monkeypatch.setattr(platform_info, "resource_root", lambda: tmp_path)
    got = []
    s = live.LiveSession(tmp_path / "out", system=f"file:{JFK}", lang="en", context="Americans",
                         on_phrase=lambda i, p, u: got.append(p))
    s.start()
    time.sleep(3)
    s.stop()
    s.join_captions(120)
    s.save_live()
    assert got and "country" in " ".join(p.text for p in got).lower()
    assert all(p.speaker == "Call" for p in got)
    from verbatim.settings import Settings

    st = Settings()
    st.engine, st.variant, st.language = "parakeet", "parakeet-v2", "en"
    res = live.finalize(s.folder, st, s.phrases, "Americans")
    assert res["final_words"] > 15 and Path(res["outputs"]["txt"]).exists()
    assert live.history(tmp_path / "out")[0] == s.folder


def test_learn_voice_records_consent(monkeypatch, tmp_path):
    from verbatim import consent, gui_vostudio, platform_info, voicelab

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(consent, "folder", lambda: tmp_path / "consent")
    monkeypatch.setattr(voicelab, "voices_dir", lambda: tmp_path / "voices")
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "ask not")
    monkeypatch.setattr(voicelab, "music_likely", lambda *a: False)
    ch = gui_vostudio.learn_voice([str(JFK), str(JFK)], dict(name="JFK test", gender="male", age="Adult",
                                                             country="United States", tone="inspiring", lang="en"),
                                  True, "Test Person")
    cv = voicelab.get(ch.voice)
    assert cv and cv.consent_id and len(cv.samples) == 2 and ch.country == "United States"
    assert consent.ConsentRegister().entries[0]["person"] == "Test Person"


def test_window_pages_switch_even_if_refresh_fails(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from verbatim import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    app = QApplication.instance() or gui._app()
    w = gui.Window()
    w.s.output_dir = str(tmp_path / "out")
    monkeypatch.setattr(w.vo, "refresh", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    w.go("voiceover")
    assert w.pages.currentIndex() == 11 and not w.mast.chapter_box.isVisibleTo(w)
    for k, i in (("live", 15), ("voice", 6), ("transcribe", 0)):
        w.go(k)
        assert w.pages.currentIndex() == i
    w.close()
    app.processEvents()
