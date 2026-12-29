# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.11: delivery styles (pace/pauses/melody, numbers only), HD passage reading, pace correction,
My sound (recording-style mastering + LoRA training plumbing)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
JFK = Path(__file__).parent / "data" / "jfk.flac"


def test_measure_plausible_on_real_speech():
    import soundfile as sf

    from verbatim import prosody

    a, sr = sf.read(JFK)
    m = prosody.measure(a, sr)
    assert 3.0 < m["rate"] < 5.5                    # ~4 syllables/s in this clip
    assert m["speech_seconds"] > 5 and 0 < m["f0_range"] < 20
    assert set(prosody.describe(m).split()) & {"pace", "pauses", "intonation,", "melody"}


def test_syllables_english_and_hindi():
    from verbatim.prosody import _syllables

    assert _syllables("beautiful") == 3 and _syllables("voice") == 1 and _syllables("story") == 2
    assert 2 <= _syllables("कहानी") <= 3


def test_plausible_clamps():
    from verbatim.prosody import plausible

    m, odd = plausible({"rate": 0.6, "pause_med": 3.0, "pause_long": 4.6, "phrase_med": 24.0, "pauses_per_min": 2})
    assert m["rate"] == 2.4 and m["pause_long"] <= 2.6 and "phrase_med" in odd


def test_learn_delivery_numbers_only(monkeypatch, tmp_path):
    import soundfile as sf

    from verbatim import platform_info, prosody

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    a, sr = sf.read(JFK)
    from scipy.signal import resample_poly

    x = resample_poly(a, 1, sr // 16000).astype(np.float32)
    monkeypatch.setattr(prosody, "load_speech", lambda *a, **k: np.concatenate([x, x]))
    monkeypatch.setattr(prosody, "asr_rate", lambda *a, **k: 4.2)
    st = prosody.learn(str(JFK), "Speech style", "en")
    assert st.rate == 4.2 and st.instruct and st.id.startswith("my-")
    saved = json.loads((tmp_path / "delivery" / "styles.json").read_text())
    assert saved[0]["name"] == "Speech style"
    assert not any(isinstance(v, list) and len(v) > 50 for v in saved[0].values())   # no audio / embeddings
    assert prosody.fish_tag(st).startswith("[")


def test_builtin_styles_ship():
    from verbatim import prosody

    b = prosody.builtin()
    assert len(b) >= 5 and all(s.instruct and 2.4 <= s.rate <= 6.8 for s in b)
    assert not any(w in " ".join(s.name + s.description for s in b).lower()
                   for w in ("freeman", "streep", "elba", "rana", "aishwarya", "pepper"))


def _fake_synth(calls, rate=4.5):
    from verbatim.tts import SAMPLE_RATE

    class FakeSynth:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            calls.append((text, voice, dict(direction or {})))
            syl = max(1, len(text) // 3)
            n = int(syl / rate / speed * SAMPLE_RATE)
            t = np.arange(n) / SAMPLE_RATE
            env = 0.5 + 0.5 * np.sin(2 * np.pi * rate * t)       # a syllable-rate envelope
            return (0.25 * env * np.sin(2 * np.pi * 150 * t)).astype(np.float32)
    return FakeSynth()


def test_hd_voices_read_passages(monkeypatch, tmp_path):
    from verbatim import platform_info, voiceover

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")
    calls = []
    script = "We began small. Then everything changed. People noticed.\n\nToday we are many."
    voiceover.create(voiceover.Request(script=script, title="flow", voice="hd:q:Ryan", music="none"),
                     str(tmp_path / "out"), None, synth=_fake_synth(calls))
    texts = [c[0] for c in calls]
    assert texts == ["We began small. Then everything changed. People noticed.", "Today we are many."]
    job = json.loads(next((tmp_path / "out").rglob("flow*.voice.json")).read_text())
    lines = job["lines"]
    assert [round(x["start"], 2) <= round(x["end"], 2) for x in lines] and lines[1]["start"] >= lines[0]["end"] - 1e-3
    calls.clear()
    voiceover.create(voiceover.Request(script=script, title="noflow", voice="hd:q:Ryan", music="none", flow=False),
                     str(tmp_path / "out"), None, synth=_fake_synth(calls))
    assert len(calls) == 4


def test_delivery_style_shapes_hd_read(monkeypatch, tmp_path):
    from verbatim import platform_info, prosody, voiceover

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")
    st = prosody.Style(id="my-slow", name="Slow", rate=3.0, pause_med=0.9, pause_long=1.8,
                       instruct="Slow and measured, with long pauses.")
    prosody.save(st)
    calls = []
    script = "First thought here.\n\nSecond thought follows.\n\nThird one ends it."
    voiceover.create(voiceover.Request(script=script, title="styled", voice="hd:q:Ryan", music="none",
                                       delivery="my-slow"), str(tmp_path / "out"), None, synth=_fake_synth(calls, 5.0))
    assert all(c[2].get("instruct") == st.instruct and c[2].get("style_tag") for c in calls)
    job = json.loads(next((tmp_path / "out").rglob("styled*.voice.json")).read_text())
    ln = job["lines"]
    gaps = [ln[i + 1]["start"] - ln[i]["end"] for i in range(len(ln) - 1)]
    assert all(g >= 1.5 for g in gaps)                     # paragraph pauses follow the style (1.8 × 1.25)
    spoken = sum(x["end"] - x["start"] for x in ln)
    raw = sum(max(1, len(t) // 3) / 5.0 for t, *_ in calls)
    assert spoken > raw * 1.05                              # slowed toward the style's 3.0 syl/s


def test_time_stretch_length():
    from verbatim.prosody import time_stretch

    x = np.sin(np.arange(48000) / 8).astype(np.float32)
    assert abs(len(time_stretch(x, 1.15)) - 55200) <= 1


def test_mysound_rights_and_recording_style(monkeypatch, tmp_path):
    from verbatim import mysound, platform_info

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    with pytest.raises(PermissionError):
        mysound.create("Band", [str(JFK)], rights=False)
    s = mysound.create("Our band", [str(JFK)], "Hindi indie rock, live drums", vocals=False, rights=True)
    assert s.profile["bands"] and len(s.songs) == 1 and Path(s.songs[0]["file"]).exists()
    ds = json.loads(mysound.dataset_json(s).read_text())
    assert ds["metadata"]["custom_tag"] == s.trigger and ds["samples"][0]["caption"].startswith("Hindi indie")
    # a bright noise take moves toward the (speech-shaped) profile
    rng = np.random.default_rng(0)
    take = (0.1 * rng.standard_normal((48000 * 4, 2))).astype(np.float32)
    before = np.abs(mysound._band_db(take) - np.array(s.profile["bands"])).mean()
    after = np.abs(mysound._band_db(mysound.apply_recording_style(take, s.profile, 1.0)) -
                   np.array(s.profile["bands"])).mean()
    assert after < before * 0.7


def test_music_request_uses_trained_sound(monkeypatch, tmp_path):
    from verbatim import music_studio as ms
    from verbatim import mysound, platform_info

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    s = mysound.create("Our band", [str(JFK)], "rock", vocals=False, rights=True)
    lora = s.folder / "train" / "lora" / "final"
    lora.mkdir(parents=True)
    s.lora, s.status = str(lora), "ready"
    mysound.save(s)
    req = ms.to_engine(ms.MusicRequest(style="rock", my_sound=s.id, sound_strength=0.8, max_mode=True), "/r", "/o")
    assert req["lora"] == str(lora) and req["lora_scale"] == 0.8 and req["caption"].startswith(s.trigger)
    assert req["dit_model"] == ms.MODELS["turbo"][0] and req["inference_steps"] == 8
    plain = ms.to_engine(ms.MusicRequest(style="rock"), "/r", "/o")
    assert plain["lora"] == ""


def test_music_train_runs_preprocess_then_training(monkeypatch, tmp_path):
    sys.path.insert(0, str(Path(__file__).parents[1] / "engine_host"))
    import engines_music

    cmds = []

    class P:
        def __init__(self, cmd, **k):
            cmds.append(cmd)
            if "--preprocess" in cmd:
                out = Path(cmd[cmd.index("--tensor-output") + 1])
                out.mkdir(parents=True, exist_ok=True)
                (out / "a.pt").write_text("x")
                self.stdout = iter(["Preprocessing 1/1"])
            else:
                (Path(cmd[cmd.index("--output-dir") + 1]) / "final").mkdir(parents=True)
                self.stdout = iter(["Epoch 1/2, Step 1", "[OK] Epoch 2/2 in 1.0s"])
            self.returncode = 0

        def wait(self):
            return 0

    import types

    monkeypatch.setitem(sys.modules, "rich", types.ModuleType("rich"))
    monkeypatch.setattr("subprocess.Popen", P)
    seen = []
    res = engines_music.train({"project_root": str(tmp_path / "ace"), "dataset_json": str(tmp_path / "d.json"),
                               "work_dir": str(tmp_path / "w"), "epochs": 2},
                              lambda f, m: seen.append(m), {"x": 1})
    assert len(cmds) == 2 and "--preprocess" in cmds[0] and "--preprocess" not in cmds[1]
    assert res["lora"].endswith("final") and any("epoch" in m.lower() for m in seen)


def test_team_pack_carries_delivery_styles(monkeypatch, tmp_path):
    from verbatim import platform_info, prosody, team

    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    monkeypatch.setattr(platform_info, "user_data_dir", lambda: a)
    prosody.save(prosody.Style(id="my-x", name="X", rate=4.0))
    pack = team.export_pack(tmp_path / "share", "Asha")
    monkeypatch.setattr(platform_info, "user_data_dir", lambda: b)
    assert team.apply(pack)["delivery"] == 1 and prosody.get("my-x").rate == 4.0
