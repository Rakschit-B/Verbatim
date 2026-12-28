# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.10: team learning (share → admin merge → apply), admin gate, natural delivery, section export,
completion notifications, separator presets, HD lip-sync audio features."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
JFK = Path(__file__).parent / "data" / "jfk.flac"


def _person(tmp: Path, name: str, monkeypatch):
    from verbatim import characters, learning, platform_info, voiceover

    home = tmp / name
    home.mkdir()
    monkeypatch.setattr(platform_info, "user_data_dir", lambda: home)
    ref = tmp / f"{name}-lyrics.txt"
    ref.write_text(f"{name} wrote this verse\nabout the morning light\n")
    d = learning.root() / "lyrics"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"x{name} {ref.name}"
    dest.write_text(ref.read_text())
    learning._save([{"id": name, "kind": "lyrics", "name": ref.stem, "file": str(dest), "words": []}])
    characters.save(characters.Character("", f"Narrator {name}", "male", voice="st:6"))
    voiceover.save_pronunciations({name.upper(): name.lower()})
    return home


def test_team_learning_share_merge_apply(monkeypatch, tmp_path):
    from verbatim import characters, learning, team, voiceover

    folder = tmp_path / "Team folder"
    packs = []
    for who in ("asha", "vikram"):
        _person(tmp_path, who, monkeypatch)
        packs.append(team.export_pack(folder, who.title()))
    assert len(team.collect(folder)) == 2
    merged = team.merge(packs + [packs[0]], tmp_path / "team.verbatimlearn", "rakschit@infinitestory.in")
    m = team.read_manifest(merged)
    assert m["counts"]["learning"] == 2 and m["counts"]["characters"] == 2 and m["team"]
    # a fresh install gets everything
    _person(tmp_path, "newhire", monkeypatch)
    res = team.apply(merged)
    assert res["learning"] == 2 and res["characters"] == 2 and res["pronunciations"] == 2
    assert len(learning.items()) == 3
    assert {c.name for c in characters.all_characters()} >= {"Narrator asha", "Narrator vikram"}
    assert voiceover.pronunciations()["ASHA"] == "asha"
    assert team.apply(merged)["learning"] == 0            # applying twice adds nothing


def test_bundled_team_pack_applies_once(monkeypatch, tmp_path):
    from verbatim import platform_info, team

    _person(tmp_path, "asha", monkeypatch)
    assets = tmp_path / "assets"
    (assets / "learning").mkdir(parents=True)
    team.export_pack(assets / "learning", "Asha")
    next((assets / "learning").glob("*.verbatimlearn")).rename(assets / "learning" / "team.verbatimlearn")
    _person(tmp_path, "fresh", monkeypatch)
    monkeypatch.setattr(platform_info, "asset", lambda n: assets / n)
    assert team.apply_bundled()["learning"] == 1
    assert team.apply_bundled() is None


def test_admin_gate_only_rakschit(monkeypatch, tmp_path):
    import msal

    from verbatim import platform_info, team

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path)
    with pytest.raises(RuntimeError):
        team.AdminSignIn()                                    # no client ID yet
    team.set_client_id("00000000-0000-0000-0000-000000000001")
    claims = {"preferred_username": "someone@infinitestory.in"}

    class FakeApp:
        def __init__(self, *a, **k):
            pass

        def initiate_device_flow(self, scopes=None):
            return {"user_code": "ABCD-1234", "verification_uri": "https://microsoft.com/devicelogin"}

        def acquire_token_by_device_flow(self, flow):
            return {"access_token": "x", "id_token_claims": dict(claims)}

    monkeypatch.setattr(msal, "PublicClientApplication", FakeApp)
    si = team.AdminSignIn()
    assert si.start()["user_code"] == "ABCD-1234"
    with pytest.raises(PermissionError):
        si.finish()
    assert team.admin_email() == ""
    claims["preferred_username"] = "Rakschit@Gmail.com"
    assert si.finish() == "rakschit@gmail.com" and team.admin_email() == "rakschit@gmail.com"
    team.sign_out()
    assert team.admin_email() == ""


def test_natural_delivery_phrases_pauses_breaths():
    from verbatim import humanize

    p = humanize.phrases("Wait... are you sure? Mr. Rao left at 5.30 p.m. today. Yes!")
    assert [k for _, k in p] == ["…", "?", ".", "!"]
    assert p[2][0] == "Mr. Rao left at 5.30 p.m. today."
    sr = humanize.SR
    calls = []

    def speak(t, sp):
        calls.append((t, sp))
        n = int(sr * 0.08 * len(t.split()))
        return (0.3 * np.sin(2 * np.pi * 180 * np.arange(n) / sr)).astype(np.float32)

    a = humanize.assemble(speak, "First thought here. Second thought follows... then a question?", 1.0, "", 0.7)
    flat = sum(len(speak(t, 1.0)) for t, _ in calls[:3])
    assert len(calls) == 6 and not np.isnan(a).any()
    assert len(a) > flat + int(0.6 * sr)                          # real pauses were added
    assert len({round(sp, 3) for _, sp in calls[:3]}) > 1         # pace varies a little
    assert np.abs(a).max() < 0.5
    b = humanize.breath()
    assert 0 < np.abs(b).max() <= 0.03


def test_pitch_shift_keeps_length():
    from verbatim import humanize

    sr = humanize.SR
    x = np.sin(2 * np.pi * 200 * np.arange(sr) / sr).astype(np.float32)
    y = humanize.shift_pitch(x, 1.0)
    assert len(y) == len(x)
    f = np.argmax(np.abs(np.fft.rfft(y[2000:-2000] * np.hanning(len(y) - 4000)))) * sr / (len(y) - 4000)
    assert 205 < f < 220                                          # 200 Hz × 2^(1/12) ≈ 212 Hz


def test_voiceover_uses_natural_delivery(monkeypatch, tmp_path):
    from verbatim import platform_info, voiceover
    from verbatim.tts import SAMPLE_RATE

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "ud")
    calls = []

    class FakeSynth:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            calls.append(text)
            n = int(len(text.split()) / 2.6 * SAMPLE_RATE)
            return (0.2 * np.sin(np.arange(n) / 10)).astype(np.float32)

    voiceover.create(voiceover.Request(script="We began very small; then everything changed", voice="st:6",
                                       music="none", natural=0.7), str(tmp_path / "out"), None, synth=FakeSynth())
    assert calls == ["We began very small;", "then everything changed"]
    calls.clear()
    voiceover.create(voiceover.Request(script="We began very small; then everything changed", title="flat", voice="st:6", music="none",
                                       natural=0.0), str(tmp_path / "out"), None, synth=FakeSynth())
    assert calls == ["We began very small; then everything changed"]


def test_section_export(tmp_path):
    from verbatim.gui_clip import export_section
    from verbatim.platform_info import ffmpeg_path

    out = tmp_path / "cut.wav"
    export_section(str(JFK), 2.0, 5.5, str(out), "wav")
    r = subprocess.run([ffmpeg_path(), "-i", str(out)], capture_output=True, text=True)
    dur = [ln for ln in r.stderr.splitlines() if "Duration" in ln][0].split("Duration: ")[1].split(",")[0]
    h, m, s = dur.split(":")
    assert abs(float(s) - 3.5) < 0.06


def test_job_ended_notification():
    from PySide6.QtWidgets import QApplication

    from verbatim.gui_shell import Job, JobCenter, page_for

    from verbatim import gui

    app = QApplication.instance() or gui._app()
    jc = JobCenter()
    seen = []
    jc.ended.connect(seen.append)
    j = jc.add("Extract audio — clip.mp4")
    j.done({"folder": str(Path.cwd())}, "Ready")
    app.processEvents()
    assert seen and seen[0] is j
    assert page_for("Extract audio — clip.mp4") == "extract"


def test_lipsync_audio_frames():
    from verbatim import lipsync

    sr = 16000
    wav = (0.1 * np.sin(2 * np.pi * 220 * np.arange(sr * 2) / sr)).astype(np.float32)
    fr = lipsync.ff_audio_frames(wav, 25)
    assert 50 <= len(fr) <= 51 and fr[0].shape == (80, 16)
    assert np.all(fr[10] <= 4.0) and np.all(fr[10] >= -4.0)
