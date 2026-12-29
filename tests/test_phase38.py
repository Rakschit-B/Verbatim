# Copyright © 2026 Infinite Story LLP. All rights reserved.
"""3.8: crash fix (GUI-thread callbacks), Extract Audio, lane mixer, beats/SFX, reference analysis, duet lyrics,
learning library, release publishing, HD voice plumbing."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _ffmpeg():
    from verbatim.audio import ffmpeg_path

    return ffmpeg_path()


def _video(path: Path, audio: bool = True, secs: int = 6):
    args = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10"]
    if audio:
        args += ["-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100"]
    args += ["-t", str(secs), "-c:v", "libx264", "-pix_fmt", "yuv420p"] + (["-c:a", "aac"] if audio else []) + [str(path)]
    subprocess.run(args, check=True)
    return path


def _fake_tiger(path: Path) -> Path:
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper, numpy_helper

    x = helper.make_tensor_value_info("mix_spec", TensorProto.FLOAT, [1, 2, 1025, 1034])
    y = helper.make_tensor_value_info("stems_spec", TensorProto.FLOAT, [1, 6, 1025, 1034])
    a = numpy_helper.from_array(np.array(0.5, np.float32), "a")
    b = numpy_helper.from_array(np.array(0.25, np.float32), "b")
    nodes = [helper.make_node("Mul", ["mix_spec", "a"], ["d"]), helper.make_node("Mul", ["mix_spec", "b"], ["m"]),
             helper.make_node("Concat", ["d", "m", "m"], ["stems_spec"], axis=1)]
    m = helper.make_model(helper.make_graph(nodes, "fake", [x], [y], [a, b]),
                          opset_imports=[helper.make_opsetid("", 17)])
    m.ir_version = 8
    onnx.save(m, str(path))
    return path


def test_gui_thread_bridge():
    from PySide6.QtCore import QObject, QThread, Signal
    from PySide6.QtWidgets import QApplication

    from verbatim import qt_workers

    app = QApplication.instance() or QApplication([])
    qt_workers.init()

    class W(QObject):
        done = Signal(object, str)

        def run(self):
            self.done.emit("x", "")

    seen = []
    w = W()
    qt_workers.connect_main(w.done, lambda r, e: seen.append(QThread.currentThread() is app.thread()))
    th = qt_workers.start(w, w.run, [w.done])
    t = time.time()
    while not seen and time.time() - t < 5:
        app.processEvents()
        time.sleep(0.01)
    th.wait(2000)
    assert seen == [True]


def test_job_methods_hop_to_gui_thread():
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication

    from verbatim import qt_workers
    from verbatim.gui_shell import Job

    app = QApplication.instance() or QApplication([])
    qt_workers.init()
    j = Job("t")
    where = []
    j.finished.connect(lambda: where.append(QThread.currentThread() is app.thread()))

    import threading

    threading.Thread(target=lambda: j.done({}, "ok")).start()
    t = time.time()
    while not where and time.time() - t < 5:
        app.processEvents()
        time.sleep(0.01)
    assert where == [True] and j.state == "done"


def test_stft_roundtrip_and_tiger_pipeline(tmp_path):
    from verbatim import soundtrack as st

    x = (np.random.default_rng(1).standard_normal(44100 * 20) * 0.1).astype(np.float32)
    assert np.abs(st.istft(st.stft(x), len(x)) - x).max() < 1e-9
    assert st.stft(np.zeros(st.SEG)).shape == (1025, st.FRAMES)
    r = st.separate_dme(x, _fake_tiger(tmp_path / "t.onnx"))
    assert np.abs(r["dialogue"] - 0.5 * x).max() < 1e-5
    assert np.abs(r["music"] - 0.25 * x).max() < 1e-5


def test_extract_from_video(tmp_path, monkeypatch):
    from verbatim import soundtrack as st

    model = _fake_tiger(tmp_path / "t.onnx")
    monkeypatch.setattr(st, "tiger_model", lambda progress=None: model)
    v = _video(tmp_path / "clip.mp4")
    rec = st.extract(v, tmp_path / "out", ("full", "dme"))
    assert set(rec["files"]) == {"full", "dialogue", "music", "effects"}
    for f in rec["files"].values():
        assert Path(f["wav"]).stat().st_size > 1000 and Path(f["mp3"]).exists()
    assert st.history(tmp_path / "out")[0]["media"] == str(v)
    silent = _video(tmp_path / "silent.mp4", audio=False)
    assert st.audio_streams(silent) == []
    with pytest.raises(RuntimeError, match="no sound track"):
        st.extract(silent, tmp_path / "out")


def test_beats_tempo_and_sfx():
    from verbatim import beats, refmusic
    from verbatim.tts import resample

    for style in ("Corporate pulse", "Hip-hop", "Electronic"):
        a = beats.generate_beats(style, 24)
        assert a.shape[1] == 2 and np.isfinite(a).all()
        bpm = refmusic.tempo(resample(a.mean(1), 48000, refmusic.SR))
        assert abs(bpm - beats.STYLES[style]["bpm"]) <= 3
    for k in beats.SFX:
        x = beats.sfx(k)
        assert x.ndim == 2 and np.abs(x).max() > 0


def test_lane_mixer_voiceover(tmp_path):
    from verbatim import mixer, voiceover
    from verbatim.tts import SAMPLE_RATE

    class FakeSynth:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            n = int(len(text.split()) / 2.6 * SAMPLE_RATE)
            t = np.arange(n) / SAMPLE_RATE
            return (0.3 * np.sin(2 * np.pi * 160 * t)).astype(np.float32)

    req = voiceover.Request(script="One line here.\n\nAnother line after a pause.", title="Lanes", voice="st:6",
                            beats="Lo-fi", sfx="Subtle transitions")
    r = voiceover.create(req, tmp_path, None, synth=FakeSynth())
    s = mixer.Session.load(r["folder"])
    assert [x.kind for x in s.lanes] == ["voice", "music", "beats", "sfx"]
    assert set(r["stems"]) == {"voice", "music", "beats", "sfx"} and Path(r["music_mp3"]).exists()
    before = Path(s.lane("music").file).read_bytes()
    voiceover.make_beats_lane(s, "Hip-hop", voiceover.lane_seconds(s))
    assert Path(s.lane("music").file).read_bytes() == before          # other lanes untouched
    s.lane("sfx").mute = True
    out = mixer.render(s)
    assert Path(out["mix_wav"]).exists() and out["duration"] > 2
    assert Path(mixer.stems_zip(s)).exists()


def test_speech_envelope_ducks_only_while_speaking():
    from verbatim.mixer import SR, speech_envelope

    v = np.zeros((SR * 6, 2), np.float32)
    v[SR:SR * 3] = 0.3 * np.sin(2 * np.pi * 200 * np.arange(SR * 2) / SR)[:, None]
    env = speech_envelope(v)
    assert env[int(SR * 2)] > 0.9 and env[int(SR * 5.5)] < 0.1


def test_reference_analysis_on_real_song():
    from verbatim import refmusic

    songs = sorted(Path("/mnt/user-data/attachments").rglob("*.mp3"))
    if not songs:
        pytest.skip("no reference audio here")
    a = refmusic.analyse(str(songs[0]))
    assert 60 <= a["bpm"] <= 190 and a["words"]


def test_duet_lyrics_round_trip():
    from verbatim import lyrics as L

    parts = L.parse("[Chorus | Duet]\n(M) Stay with me\n(F) I will\n(Both) Till the light\n[Verse | Male]\nA line\n"
                    "[Bridge]\nMale: he says\nFemale: she says")
    assert parts[0].singer == "duet" and parts[0].voices == ["m", "f", "b"]
    assert parts[2].singer == "duet" and parts[2].lines == ["he says", "she says"]
    ace = L.Sheet("x", "en", parts).to_ace()
    assert "[female]" in ace and "[male and female together]" in ace
    p = L._prompt("love", "hi", L.duet_plan(), "romantic", ["ref lyric"], True)
    assert "(M), (F) or (Both)" in p and "Devanagari" in p and "never copy" in p


def test_learning_library(tmp_path, monkeypatch):
    from verbatim import learning, platform_info, taste

    monkeypatch.setattr(platform_info, "user_data_dir", lambda: tmp_path / "data")
    (tmp_path / "data").mkdir()
    lyr = tmp_path / "fav.txt"
    lyr.write_text("हम तुम एक कमरे में बंद हों\nOne line in English", encoding="utf-8")
    it = learning.add(lyr, "lyrics")
    assert it["lang"] == "hi" and learning.lyric_references("hi")[0].startswith("हम")
    from verbatim.beats import generate_beats
    from verbatim.mixer import write

    song = tmp_path / "groove.wav"
    write(song, generate_beats("Electronic", 15))
    it2 = learning.add(song, "music", "edm, club", tmp_path / "out")
    assert "words" in it2 and it2["analysis"]["bpm"]
    assert taste.profile(tmp_path / "out").get("edm, club", 0) > 0 or taste.profile(tmp_path / "out")
    learning.remove(it2["id"], tmp_path / "out")
    assert all(e.get("item") != it2["id"] for e in taste.load(tmp_path / "out")["events"])
    assert [d["kind"] for d in learning.items()] == ["lyrics"]


def test_publish_checks_files(tmp_path):
    from verbatim import publish

    d = tmp_path / "VERBATIM 3.8.0"
    d.mkdir()
    dmg = d / "VERBATIM-3.8.0-mac-arm64.dmg"
    dmg.write_bytes(b"x" * 1000)
    sha = hashlib.sha256(dmg.read_bytes()).hexdigest()
    man = {"version": "3.8.0", "assets": {"mac-arm64": {
        "url": "https://github.com/Rakschit-B/Verbatim/releases/download/v3.8.0/" + dmg.name, "sha256": sha}}}
    (d / "latest.json").write_text(json.dumps(man))
    info = publish.inspect(d)
    assert info["version"] == "3.8.0" and info["repo"] == "Rakschit-B/Verbatim"
    dmg.write_bytes(b"y" * 1000)
    with pytest.raises(ValueError, match="checksum"):
        publish.inspect(d)


def test_hd_voices_hidden_until_installed(monkeypatch, tmp_path):
    from verbatim import hdvoice, platform_info, tts

    monkeypatch.setattr(platform_info, "models_dir", lambda: tmp_path)
    assert hdvoice.voices("en") == []
    assert all(not v.id.startswith("hd:") for v in tts.voices_for("en"))
    assert hdvoice.NOTES["whisper"] and hdvoice.TAGS["excited"] == "[excited]"
    assert set(hdvoice.ENGINES) == {"fish", "qwen-custom", "qwen-design", "qwen-base", "voxcpm"}


def test_engine_host_has_hd_op():
    src = Path(__file__).resolve().parents[1] / "engine_host" / "host.py"
    assert '"hd_tts": op_hd_tts' in src.read_text()
