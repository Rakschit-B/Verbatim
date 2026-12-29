"""3.12 (repos 5–7): Video Maker, recorded samples, voice comparison, dataset checks."""
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

ffmpeg = shutil.which("ffmpeg")


def test_plan_shots_covers_timeline():
    from verbatim.videomaker import plan_shots
    cues = [(0.0, 3.0, "a"), (3.0, 9.5, "b"), (9.5, 12.0, "c")]
    shots = plan_shots(cues, 12.0, 4.0)
    assert shots[0][0] == pytest.approx(0.0)
    assert sum(b - a for a, b, _ in shots) == pytest.approx(12.0, abs=0.05)
    assert all(b - a <= 4.0 + 1e-6 for a, b, _ in shots)


def test_write_ass_and_srt(tmp_path):
    from verbatim import videomaker as vm
    req = vm.VideoRequest(aspect="9:16", sub_color="#FFFFFF")
    p = tmp_path / "s.ass"
    vm.write_ass([(0.0, 1.5, "Hello there, this is a fairly long subtitle line to wrap"), (1.5, 3.0, "Bye")], p, req)
    s = p.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in s and "PlayResY: 1920" in s
    assert s.count("Dialogue:") == 2
    srt = tmp_path / "a.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,500\nHello\n\n2\n00:00:01,500 --> 00:00:03,000\nBye\n", encoding="utf-8")
    assert vm.read_srt(srt) == [(0.0, 1.5, "Hello"), (1.5, 3.0, "Bye")]


def test_keywords_and_clean():
    from verbatim import videomaker as vm
    assert "Title:" not in vm.clean_script("Title: X\n\n**Narrator:** Clean energy for Delhi.")
    k = vm.keywords("Solar panels glitter over Delhi rooftops at sunrise")
    assert k and all(w.islower() for w in k)


@pytest.mark.skipif(not ffmpeg, reason="needs ffmpeg")
def test_make_with_local_footage(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from verbatim import videomaker as vm
    from verbatim.tts import SAMPLE_RATE
    clips = tmp_path / "clips"
    clips.mkdir()
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30",
                    "-t", "4", "-pix_fmt", "yuv420p", str(clips / "a.mp4")], check=True)
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "mandelbrot=size=640x480",
                    "-frames:v", "1", str(clips / "b.jpg")], check=True)

    class S:
        quality = "studio"

        def speak(self, text, lang, voice, speed=1.0, direction=None):
            n = int(len(text) / 14 * SAMPLE_RATE)
            return (0.2 * np.sin(np.arange(n) / 9)).astype(np.float32)

    r = vm.make(vm.VideoRequest(script="Every great brand begins with a story.\n\nToday that idea powers what we do.",
                                title="T", aspect="1:1", sources=["local"], local_folder=str(clips), voice="st:6",
                                music="none", transition="dip"), str(tmp_path / "out"), lambda f, m: None, synth=S())
    v = r["videos"][0]
    assert Path(v).exists() and r["duration"] > 2
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", v], capture_output=True, text=True).stderr
    assert "1080x1080" in out and "Audio" in out


def test_dataset_outliers():
    from verbatim.sovits import check_rows
    rows = [{"text": "x" * 60, "seconds": 4.0} for _ in range(6)] + [{"text": "x" * 5, "seconds": 8.0}]
    notes = check_rows(rows)
    assert notes[-1].startswith("too few") and not any(notes[:-1])
    assert check_rows(rows[:2]) == ["", ""]


def test_voice_similarities(monkeypatch):
    from verbatim import voicequality as vq
    monkeypatch.setattr(vq, "embedding", lambda a, sr: (lambda e: e / np.linalg.norm(e))(np.array([a[0], a[1], 1.0])))
    sr = 16000
    a = np.ones(sr * 2) * 0.1
    b = np.ones(sr * 2) * 0.1
    c = np.concatenate([[5.0, -5.0], np.zeros(sr * 2)])
    pairs = vq.voice_similarities([("A", a, sr), ("B", b, sr), ("C", c, sr)])
    assert pairs[0][:2] == ("A", "B") and pairs[0][2] > 0.99
    assert len(pairs) == 3


def test_videomaker_page_and_record_dialog(qtbot=None):
    from verbatim.gui import _app
    _app()
    from verbatim.gui_record import PROMPTS, RecordDialog
    d = RecordDialog(None, "hi")
    assert d.prompt.count() == len(PROMPTS["hi"])
    from verbatim.gui_videomaker import VideoMaker

    class W:
        class s:
            output_dir = "/tmp"
    p = VideoMaker(W())
    p.topic.setText("Clean energy")
    r = p._request()
    assert r.topic == "Clean energy" and r.aspect == "9:16" and "local" in r.sources


def test_storage_knows_video_maker(tmp_path):
    from verbatim import storage
    vm = tmp_path / "Video Maker"
    (vm / "20261229 X").mkdir(parents=True)
    (vm / "20261229 X" / "x.mp4").write_bytes(b"0" * 100)
    (vm / ".footage").mkdir()
    (vm / ".footage" / "c.mp4").write_bytes(b"0" * 50)
    items = storage.scan(str(tmp_path))
    kinds = {i.kind for i in items}
    assert "Video" in kinds and "Stock footage cache" in kinds
