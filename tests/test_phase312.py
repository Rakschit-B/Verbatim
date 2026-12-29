# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.12: voice quality (cleaning, scoring, best window, run-on, review), multi-sample voice profiles,
inline performance tags, storage & deletion, Infinite Story sign-in, audiobook export, VoxCPM2 routing."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
JFK = Path(__file__).parent / "data" / "jfk.flac"


def _jfk():
    import soundfile as sf

    a, sr = sf.read(JFK)
    a = a.mean(1) if a.ndim > 1 else a
    return a.astype(np.float32), sr


# ------------------------------------------------------------------ voice quality
def test_reference_cleaning_and_score():
    from verbatim import voicequality as vq

    a, sr = _jfk()
    pad = np.concatenate([np.zeros(sr * 2, np.float32), a * 0.05, np.zeros(sr * 2, np.float32)])
    c = vq.preprocess_reference(pad, sr)
    assert len(c) < len(pad) - sr * 3                        # edge silence trimmed
    assert 0.05 < np.sqrt(np.mean(c ** 2)) < 0.3             # quiet recording boosted
    good = vq.quality(c, sr, music=False)
    noisy = vq.quality(c + 0.08 * np.random.default_rng(0).standard_normal(len(c)).astype(np.float32), sr,
                       music=False)
    short = vq.quality(c[: sr * 2], sr, music=False)
    clipped = vq.quality(np.clip(c * 6, -1, 1), sr, music=False)
    assert good.score > noisy.score and good.score > short.score and good.score > clipped.score
    assert any("noise" in i.lower() for i in noisy.issues) and any("short" in i.lower() for i in short.issues)
    assert any("clipping" in i.lower() for i in clipped.issues)


def test_best_window_and_combine():
    from verbatim import voicequality as vq

    a, sr = _jfk()
    noise = 0.004 * np.random.default_rng(1).standard_normal(sr * 10).astype(np.float32)
    s, e = vq.best_window(np.concatenate([noise, a, noise]), sr)
    assert 6 * sr <= e - s <= 15.5 * sr
    assert s >= 8 * sr                                        # picks the speech, not the noise
    ref, text = vq.combine([(a[:sr * 5], "one"), (a[sr * 5:], "two")], sr)
    assert text == "one two" and len(ref) > len(a)


def test_runaway_detect_and_trim():
    from verbatim import voicequality as vq

    a, sr = _jfk()
    tail = 0.2 * np.random.default_rng(2).standard_normal(sr // 2).astype(np.float32)
    bad = np.concatenate([a, np.zeros(sr * 3, np.float32), tail])
    assert vq.has_runaway(bad, sr) and not vq.has_runaway(a, sr)
    t = vq.trim_output(bad, sr)
    assert len(t) <= len(a) + sr * 0.3


def test_word_error_rate_and_review(monkeypatch):
    from verbatim import voicequality as vq

    assert vq.word_error_rate("ask not what your country can do", "ask not what your country can do") == 0
    assert vq.word_error_rate("[laugh] hello there friend", "hello there friend") == 0
    a, sr = _jfk()
    ok = vq.review(a, sr, "and so my fellow americans", transcriber=lambda *_: "and so my fellow americans")
    bad = vq.review(a, sr, "and so my fellow americans", transcriber=lambda *_: "banana")
    assert not ok.retake and bad.retake and bad.score < ok.score


def test_speaker_similarity_separates_voices():
    from verbatim import voicequality as vq

    p = Path("/home/claude/build/cache/models/speaker/campplus_en_voxceleb_16k.onnx")
    if not p.exists():
        pytest.skip("speaker model not available here")
    vq.speaker_model = lambda progress=None: p
    vq._SPK.clear()
    a, sr = _jfk()
    same = vq.similarity(a[:sr * 5], sr, a[sr * 5:], sr)
    t = np.sin(2 * np.pi * 220 * np.arange(sr * 4) / sr).astype(np.float32) * 0.3
    other = vq.similarity(a, sr, t, sr)
    assert same > 0.5 > other


# ------------------------------------------------------------------ voice profiles
def test_voice_profile_samples(monkeypatch, tmp_path):
    from verbatim import platform_info, voicelab

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "auto transcript")
    cv = voicelab.create_from_recording(str(JFK), "Narrator", "male", consent_id="c-1", remove_music=False)
    assert len(cv.samples) == 1 and cv.samples[0]["quality"] > 0 and cv.ref_text == "auto transcript"
    smp = voicelab.add_sample(cv, str(JFK), "second take", remove_music=False)
    cv = voicelab.get(cv.id)
    assert len(cv.samples) == 2 and smp["text"] == "second take"
    assert "second take" in cv.ref_text and "auto transcript" in cv.ref_text
    voicelab.set_sample(cv, 0, text="fixed words")
    cv = voicelab.get(cv.id)
    assert "fixed words" in cv.ref_text
    voicelab.set_sample(cv, 1, use=False)
    cv = voicelab.get(cv.id)
    assert "second take" not in cv.ref_text
    voicelab.remove_sample(cv, 1)
    assert len(voicelab.get(cv.id).samples) == 1


def test_clone_engine_preference(monkeypatch):
    from verbatim import hdvoice

    ready = {"voxcpm", "qwen-base"}
    monkeypatch.setattr(hdvoice, "model_ready", lambda k: k in ready)
    monkeypatch.setattr(hdvoice, "engine_available", lambda k: True)
    assert hdvoice._clone_engine("hi") == "voxcpm"            # Hindi: VoxCPM2 (Qwen has no Hindi)
    assert hdvoice._clone_engine("en", "qwen-base") == "qwen-base"
    assert hdvoice._clone_engine("en", "fish") == "voxcpm"    # preferred engine not installed → next best
    assert hdvoice.chunk_text("Short line.") == ["Short line."]
    long = " ".join(["This is sentence number %d of a long script." % i for i in range(30)])
    ch = hdvoice.chunk_text(long, 200)
    assert all(len(c) <= 260 for c in ch) and " ".join(ch) == long


def test_hd_speak_reviews_and_retakes(monkeypatch, tmp_path):
    from verbatim import hdvoice, voicequality as vq

    calls = []
    a, sr = _jfk()
    runon = np.concatenate([a, np.zeros(sr * 3, np.float32), 0.3 * np.ones(sr // 2, np.float32)])

    def fake_once(text, lang, vid, d, seed):
        calls.append(seed)
        return (runon if len(calls) == 1 else a), sr
    monkeypatch.setattr(hdvoice, "_speak_once", fake_once)
    monkeypatch.setattr(hdvoice, "_reference_audio", lambda vid: None)
    monkeypatch.setattr(hdvoice, "_transcriber", lambda lang: None)
    monkeypatch.setattr(vq, "trim_output", lambda x, s, **k: x)      # let the review see the run-on
    out, _ = hdvoice.speak("Hello there.", "en", "hd:d:x", {})
    assert len(calls) == 2 and len(out) == len(a)


# ------------------------------------------------------------------ inline tags
def test_inline_tags_parse_and_render():
    from verbatim import texttags as T

    p = T.parse("Hi [pause 500ms] there. [slow]Take it easy[/slow] [spell]GPU[/spell] [[VERBATIM|ver-bay-tim]] "
                "[laugh] [pause 1.5s]")
    kinds = [x[0] for x in p]
    assert ("pause", 0.5) in p and ("pause", 1.5) in p and kinds.count("say") >= 4
    assert any(x[0] == "say" and x[1] == "Take it easy" and x[2] < 1 for x in p)
    assert any(x[0] == "say" and "G P U" in x[1] for x in p)
    assert "ver-bay-tim" in T.plain("Say [[VERBATIM|ver-bay-tim]] now") and "[" not in T.plain("a [laugh] b")
    keep = T.parse("ha [laugh] ok", keep_perform=True)
    assert "[laugh]" in keep[0][1]
    a = T.render("One [pause 1s] two", lambda t, m: np.ones(1000, np.float32) * 0.1, 1000)
    assert len(a) == 3000


def test_voiceover_honours_pause_tags(monkeypatch, tmp_path):
    from verbatim import platform_info, voiceover
    from verbatim.tts import SAMPLE_RATE

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")
    calls = []

    class S:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            calls.append((text, round(speed, 2)))
            return (0.2 * np.sin(np.arange(int(SAMPLE_RATE * 0.5)) / 9)).astype(np.float32)

    res = voiceover.create(voiceover.Request(script="Wait [pause 2s] now [slow]listen[/slow].", title="tags",
                                             voice="st:6", music="none", natural=0.0), str(tmp_path / "o"), None,
                           synth=S())
    assert [c[0] for c in calls] == ["Wait", "now", "listen."]
    assert calls[2][1] < calls[1][1]
    assert res["duration"] >= 3.4
    srt = next(Path(res["folder"]).rglob("*.srt")).read_text()
    assert "[pause" not in srt and "[slow]" not in srt


def test_audiobook_has_chapters(monkeypatch, tmp_path):
    import subprocess

    from verbatim import platform_info, voiceover
    from verbatim.platform_info import ffmpeg_path
    from verbatim.tts import SAMPLE_RATE

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")

    class S:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            return (0.2 * np.sin(np.arange(int(SAMPLE_RATE * 1.0)) / 9)).astype(np.float32)

    script = "Chapter one begins.\n\nChapter two follows.\n\nChapter three ends."
    res = voiceover.create(voiceover.Request(script=script, title="book", voice="st:6", music="none", natural=0.0),
                           str(tmp_path / "o"), None, synth=S())
    m4b = Path(res["audiobook"])
    assert m4b.exists()
    r = subprocess.run([ffmpeg_path(), "-i", str(m4b)], capture_output=True, text=True)
    assert r.stderr.count("Chapter #") == 3


# ------------------------------------------------------------------ storage
def _fake_world(tmp_path, monkeypatch):
    from verbatim import platform_info

    out = tmp_path / "out"
    (out / "Voiceovers" / "old run").mkdir(parents=True)
    (out / "Voiceovers" / "old run" / "v.wav").write_bytes(b"x" * 5000)
    (out / "Voiceovers" / "old run" / ".takes").mkdir()
    (out / "Voiceovers" / "old run" / ".takes" / "a.npy").write_bytes(b"y" * 3000)
    (out / "Music Studio" / "song").mkdir(parents=True)
    (out / "Music Studio" / "song" / "s.mp3").write_bytes(b"z" * 2000)
    (out / "Project A").mkdir()
    (out / "Project A" / "t.txt").write_text("hello")
    old = time.time() - 90 * 86400
    for p in (out / "Voiceovers" / "old run").rglob("*"):
        os.utime(p, (old, old))
    os.utime(out / "Voiceovers" / "old run", (old, old))
    ud = tmp_path / "ud"
    monkeypatch.setattr(platform_info, "user_data_dir", lambda: ud)
    (ud / "models" / "runtimes" / "music").mkdir(parents=True)
    (ud / "models" / "runtimes" / "music" / "big.bin").write_bytes(b"m" * 9000)
    return out


def test_storage_scan_and_delete(tmp_path, monkeypatch):
    from verbatim import storage

    out = _fake_world(tmp_path, monkeypatch)
    monkeypatch.setattr(storage, "_trash", lambda p: False)        # no system trash in the test runner
    items = storage.scan(out)
    kinds = {(i.group, i.kind) for i in items}
    assert ("Work", "Voiceover") in kinds and ("Work", "Music") in kinds and ("Work", "Transcript project") in kinds
    assert ("Cache", "Re-take cache") in kinds and ("Engines & models", "Engine runtime") in kinds
    old = storage.suggest_old(items, 60)
    assert {i.name for i in old} >= {"old run"} and "song" not in {i.name for i in old}
    res = storage.delete([i for i in items if i.name == "song"], permanent=True)
    assert res["deleted"] == 1 and not (out / "Music Studio" / "song").exists()
    storage.mark_running(out / "Voiceovers" / "old run")
    res = storage.delete([i for i in items if i.name == "old run"], permanent=True)
    assert res["failed"] and (out / "Voiceovers" / "old run").exists()
    storage.mark_running(out / "Voiceovers" / "old run", False)


def test_storage_library_voice_delete_and_usage(tmp_path, monkeypatch):
    from verbatim import characters, storage, voicelab

    out = _fake_world(tmp_path, monkeypatch)
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "")
    monkeypatch.setattr(storage, "_trash", lambda p: False)
    cv = voicelab.create_from_recording(str(JFK), "Narrator", "male", consent_id="c-1", remove_music=False)
    characters.save(characters.Character("", "Hero", "male", voice=cv.id))
    items = storage.scan(out, include_models=False)
    v = next(i for i in items if i.registry == "voice")
    assert v.used_by and "Hero" in v.used_by[0]
    assert v not in storage.unused_voices(items)
    storage.delete([v], permanent=True)
    assert voicelab.get(cv.id) is None


def test_library_creation_target_is_safe(tmp_path, monkeypatch):
    from verbatim import storage
    from verbatim.library import Item

    out = _fake_world(tmp_path, monkeypatch)
    it = Item("voiceover", "x", folder=str(out / "Voiceovers" / "old run"))
    t, size = storage.creation_target(it, out)
    assert t == [(out / "Voiceovers" / "old run").resolve()] and size > 0
    root = Item("music", "y", folder=str(out / "Music Studio"), files={"a": str(out / "Music Studio" / "song" / "s.mp3")})
    t, _ = storage.creation_target(root, out)
    assert t == [out / "Music Studio" / "song" / "s.mp3"]       # never the whole category folder
    assert storage.creation_target(Item("x", "z", folder=str(out)), out)[0] == []


# ------------------------------------------------------------------ sign-in
def test_access_allow_list(monkeypatch):
    from verbatim import access

    cfg = {"client_id": "x", "tenant_id": "", "domains": ["infinitestory.in"], "emails": ["rakschit@gmail.com"]}
    assert access.allowed("Priya@InfiniteStory.in", "", cfg)
    assert access.allowed("rakschit@gmail.com", "", cfg)
    assert not access.allowed("someone@gmail.com", "", cfg)
    assert not access.allowed("evil@infinitestory.in.attacker.com", "", cfg)
    cfg["tenant_id"] = "TENANT-1"
    assert access.allowed("priya@infinitestory.in", "tenant-1", cfg)
    assert not access.allowed("priya@infinitestory.in", "other-tenant", cfg)


def test_access_sign_in_flow(monkeypatch, tmp_path):
    import msal

    from verbatim import access, platform_info

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    monkeypatch.setenv("VERBATIM_AUTH_CLIENT_ID", "00000000-0000-0000-0000-000000000002")
    monkeypatch.setattr(access, "_persist", lambda c: None)
    claims = {"preferred_username": "outsider@gmail.com", "tid": "t"}

    class FakeApp:
        def __init__(self, *a, **k):
            pass

        def initiate_device_flow(self, scopes=None):
            return {"user_code": "XYZ", "verification_uri": "https://microsoft.com/devicelogin"}

        def acquire_token_by_device_flow(self, flow):
            return {"access_token": "a", "id_token_claims": dict(claims)}

    monkeypatch.setattr(msal, "PublicClientApplication", FakeApp)
    si = access.SignIn()
    assert si.start()["user_code"] == "XYZ"
    with pytest.raises(PermissionError):
        si.finish()
    assert not access.valid_offline()
    claims["preferred_username"] = "priya@infinitestory.in"
    assert si.finish() == "priya@infinitestory.in" and access.valid_offline()
    s = access.session()
    s["verified"] = time.time() - 15 * 86400
    access._save_session(s)
    assert not access.valid_offline()                          # 14 days offline → sign in again
    monkeypatch.delitem(__import__("sys").modules, "pytest", raising=False)
    monkeypatch.setenv("VERBATIM_FORCE_SIGNIN", "1")
    assert access.needs_sign_in()                               # a Microsoft app ID is configured (env)
    monkeypatch.delenv("VERBATIM_AUTH_CLIENT_ID")
    monkeypatch.setattr(access, "config", lambda: {**access.DEFAULT, "client_id": ""})
    assert not access.needs_sign_in()                           # nothing configured yet → open (until January)
    access.sign_out()
    assert access.signed_in_email() == ""


def test_gui_storage_and_profile_pages(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from verbatim import gui, platform_info, voicelab

    app = QApplication.instance() or gui._app()
    out = _fake_world(tmp_path, monkeypatch)
    monkeypatch.setattr(voicelab, "transcribe_clip", lambda *a, **k: "hello")
    cv = voicelab.create_from_recording(str(JFK), "Narrator", "male", consent_id="c-1", remove_music=False)
    from verbatim.gui_voiceprofile import VoiceProfileDialog

    d = VoiceProfileDialog(None, cv.id)
    assert d.table.rowCount() == 1
    from verbatim import storage
    from verbatim.gui_storage import StoragePage

    class W:
        class s:
            output_dir = str(out)
    p = StoragePage(W())
    p.items = storage.scan(out)
    p.summary()
    p.fill()
    p.select_caches()
    assert p.del_btn.isEnabled() and p.table.rowCount() == len(p.items)
    app.processEvents()
