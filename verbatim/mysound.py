# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""My sound (3.11): teach the music model *your* music — your singing, your drummer, your guitar, your mix.

Two layers:

1. **Trained sound (LoRA).** ACE-Step 1.5 is fine-tuned on a handful of your own / your team's songs (a LoRA:
   a small add-on file, ~50–200 MB). Afterwards "My sound: <name>" in Music Studio steers every new song toward
   that playing and singing style — grooves, guitar tones, vocal phrasing, arrangement habits. ACE-Step's own
   guide: ~8 songs, about an hour on a 12 GB NVIDIA GPU; on a Mac GPU expect several hours; the Cloud GPU is
   the quick route. A trigger word is added to every caption so the sound can be switched on and off.

2. **Recording style (instant, no training).** The average tonal balance (1/3-octave spectrum), loudness,
   punch (crest factor) and stereo width of your recordings. "Master like our recordings" EQ-matches and
   loudness-matches every new take to that, so it sits next to your own tracks.

Only use recordings you own or have the rights to — the trainer asks you to confirm that.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SR = 48000
BANDS = np.array([31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
                  2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000])


@dataclass
class Sound:
    id: str
    name: str
    style_words: str = ""                 # e.g. "Hindi indie rock, live drums, warm male vocal, clean guitar"
    songs: list = field(default_factory=list)   # [{"file", "lyrics", "vocals"}]
    trigger: str = ""
    lora: str = ""                         # trained adapter folder ("" = not trained yet)
    trained: str = ""
    profile: dict = field(default_factory=dict)  # recording style
    rights: bool = False
    status: str = "new"                    # new | training | ready | failed
    note: str = ""

    @property
    def folder(self) -> Path:
        return root() / self.id


def root() -> Path:
    from .platform_info import user_data_dir

    p = user_data_dir() / "sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _file(sid: str) -> Path:
    return root() / sid / "sound.json"


def all_sounds() -> list[Sound]:
    out = []
    for p in sorted(root().glob("*/sound.json")):
        try:
            out.append(Sound(**json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError):
            pass
    return out


def get(sid: str) -> Sound | None:
    try:
        return Sound(**json.loads(_file(sid).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def save(s: Sound):
    s.folder.mkdir(parents=True, exist_ok=True)
    _file(s.id).write_text(json.dumps(asdict(s), ensure_ascii=False, indent=1), encoding="utf-8")


def delete(sid: str):
    shutil.rmtree(root() / sid, ignore_errors=True)


def create(name: str, files: list[str], style_words: str = "", vocals: bool = True, rights: bool = False,
           progress=None) -> Sound:
    if not rights:
        raise PermissionError("Confirm the songs are yours or your team's (or that you hold the rights).")
    if len(files) < 1:
        raise ValueError("Add at least one song (4–10 is best for training).")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "sound"
    sid = f"{slug}-{int(time.time()) % 100000}"
    s = Sound(id=sid, name=name, style_words=style_words.strip(), rights=True,
              trigger=f"vbtm_{re.sub(r'[^a-z0-9]', '', slug)[:12] or 'sound'}")
    songs = s.folder / "songs"
    songs.mkdir(parents=True, exist_ok=True)
    for k, f in enumerate(files):
        if progress:
            progress(0.05 + 0.5 * k / len(files), f"Copying {Path(f).name}…")
        dst = songs / f"{k + 1:02d} {Path(f).stem[:50]}.wav"
        _to_wav(f, dst)
        s.songs.append({"file": str(dst), "name": Path(f).name, "vocals": bool(vocals), "lyrics": ""})
    if progress:
        progress(0.6, "Measuring your recording style…")
    s.profile = recording_style([x["file"] for x in s.songs])
    s.status = "new"
    save(s)
    return s


def _to_wav(src: str, dst: Path, seconds: float = 240):
    from .dub import _ffmpeg

    rc, err = _ffmpeg(["-i", str(src), "-t", str(seconds), "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le",
                       str(dst)])
    if rc != 0 or not dst.exists():
        raise RuntimeError(f"Could not read {Path(src).name}: {err[-200:]}")


# ------------------------------------------------------------------ recording style (no training)
def _band_db(a: np.ndarray, sr: int = SR) -> np.ndarray:
    """Average 1/3-octave levels (dB) of a stereo/mono signal, loudness-independent (mean removed)."""
    x = a.mean(1) if a.ndim > 1 else a
    n = 8192
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    hop = n // 2
    k = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(min(k, 4000))[:, None] * max(1, k // 4000)
    idx = idx[idx[:, -1] < len(x)]
    spec = np.mean(np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1)) ** 2, 0)
    f = np.fft.rfftfreq(n, 1 / sr)
    out = []
    for c in BANDS:
        lo, hi = c / 2 ** (1 / 6), c * 2 ** (1 / 6)
        m = (f >= lo) & (f < hi)
        out.append(10 * np.log10(spec[m].mean() + 1e-20) if m.any() else -200.0)
    out = np.array(out)
    return out - np.mean(out[(BANDS >= 100) & (BANDS <= 8000)])


def _loudness(a: np.ndarray, sr: int = SR) -> float:
    """Same loudness measure the Music Studio master uses (RMS of active 400 ms blocks)."""
    mono = a.mean(1) if a.ndim > 1 else a
    fr = int(0.4 * sr)
    n = len(mono) // fr
    if not n:
        return -70.0
    blocks = (mono[:n * fr].reshape(n, fr) ** 2).mean(1)
    active = blocks[blocks > blocks.max() * 1e-3] if blocks.max() > 0 else blocks
    return float(-0.691 + 10 * np.log10(active.mean() + 1e-12)) if len(active) else -70.0


def recording_style(files: list[str]) -> dict:
    """Your recordings → tonal balance, loudness, punch and width."""
    from .voicelab import decode

    bands, louds, crest, width = [], [], [], []
    for f in files:
        a = decode(f, SR, 2)
        if len(a) < SR * 3:
            continue
        a = a[: SR * 240]
        bands.append(_band_db(a))
        louds.append(_loudness(a))
        rms = np.sqrt(np.mean(a ** 2)) + 1e-9
        crest.append(float(20 * np.log10(np.abs(a).max() / rms + 1e-9)))
        mid, side = (a[:, 0] + a[:, 1]) / 2, (a[:, 0] - a[:, 1]) / 2
        width.append(float(np.sqrt(np.mean(side ** 2)) / (np.sqrt(np.mean(mid ** 2)) + 1e-9)))
    if not bands:
        return {}
    return {"bands": np.median(bands, 0).round(2).tolist(), "lufs": round(float(np.median(louds)), 1),
            "crest": round(float(np.median(crest)), 1), "width": round(float(np.median(width)), 3),
            "songs": len(bands)}


def apply_recording_style(a: np.ndarray, profile: dict, amount: float = 0.8, sr: int = SR) -> np.ndarray:
    """EQ-match (±8 dB, smooth), width-match and loudness-match a take to your recording style."""
    if not profile or "bands" not in profile:
        return a
    a = np.asarray(a, dtype=np.float32)
    if a.ndim == 1:
        a = np.stack([a, a], 1)
    diff = (np.array(profile["bands"]) - _band_db(a, sr)) * amount
    diff = np.convolve(np.pad(diff, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")   # smooth across bands
    diff = np.clip(diff, -8, 8)
    n = 4096
    f = np.fft.rfftfreq(n, 1 / sr)
    g_db = np.interp(np.log10(np.maximum(f, 20)), np.log10(BANDS), diff, left=diff[0], right=diff[-1])
    h = np.fft.irfft(10 ** (g_db / 20), n)
    h = np.roll(h, n // 2) * np.hanning(n)                          # linear-phase FIR
    from scipy.signal import fftconvolve

    y = np.stack([fftconvolve(a[:, c], h, mode="same") for c in range(2)], 1).astype(np.float32)
    w = profile.get("width")
    if w:
        mid, side = (y[:, 0] + y[:, 1]) / 2, (y[:, 0] - y[:, 1]) / 2
        cur = np.sqrt(np.mean(side ** 2)) / (np.sqrt(np.mean(mid ** 2)) + 1e-9)
        k = float(np.clip((w / max(cur, 1e-3)) ** amount, 0.5, 1.8))
        side = side * k
        y = np.stack([mid + side, mid - side], 1).astype(np.float32)
    if profile.get("lufs") is not None:
        from .music import loudness_normalise

        y = loudness_normalise(y, float(np.clip(profile["lufs"], -20, -7)))
    return y


# ------------------------------------------------------------------ training (LoRA)
def dataset_json(s: Sound) -> Path:
    samples = []
    for x in s.songs:
        lyr = (x.get("lyrics") or "").strip()
        samples.append({"audio_path": x["file"], "filename": Path(x["file"]).name,
                        "caption": s.style_words or s.name, "lyrics": lyr if lyr else "[Instrumental]",
                        "is_instrumental": not x.get("vocals") or not lyr, "custom_tag": s.trigger})
    p = s.folder / "dataset.json"
    p.write_text(json.dumps({"metadata": {"custom_tag": s.trigger, "tag_position": "prepend", "genre_ratio": 0},
                             "samples": samples}, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def transcribe_lyrics(s: Sound, settings, progress=None):
    """Lyrics for the vocal songs (better training): VERBATIM's own transcriber on the isolated vocals."""
    from . import pipeline

    for k, x in enumerate(s.songs):
        if not x.get("vocals") or x.get("lyrics"):
            continue
        if progress:
            progress(0.05 + 0.4 * k / len(s.songs), f"Writing down the lyrics of {x['name']}…")
        try:
            r = pipeline.transcribe_file(Path(x["file"]), settings)
            text = "\n".join(seg.text.strip() for seg in getattr(r, "segments", []) if seg.text.strip())
            x["lyrics"] = text[:4000]
        except Exception as exc:  # noqa: BLE001
            x["lyrics"] = ""
            s.note = f"Lyrics skipped for some songs ({exc})"[:200]
    save(s)


def estimate_minutes(s: Sound, epochs: int = 60) -> tuple[float, str]:
    from .cloud import active_for
    from .platform_info import IS_APPLE_SILICON

    songs = max(1, len(s.songs))
    if active_for("music"):
        return songs * epochs * 0.06, "Cloud GPU"
    if IS_APPLE_SILICON:
        return songs * epochs * 0.45, "this Mac's GPU"
    return songs * epochs * 0.15, "this PC's GPU (NVIDIA) — very slow without one"


def train(s: Sound, progress=None, epochs: int = 60, rank: int = 32) -> Sound:
    from .music_studio import checkpoints_root, ensure_models
    from .runtimes import EngineHost

    say = progress or (lambda f, m: None)
    if not s.rights:
        raise PermissionError("This sound has no rights confirmation.")
    ensure_models(say)
    ds = dataset_json(s)
    s.status, s.note = "training", ""
    save(s)
    host = EngineHost.get("music", say)
    try:
        res = host.request("music_train", progress=say, project_root=str(checkpoints_root()),
                           dataset_json=str(ds), work_dir=str(s.folder / "train"), epochs=int(epochs),
                           rank=int(rank))
    except Exception as exc:
        s.status, s.note = "failed", str(exc)[-400:]
        save(s)
        raise
    s.lora, s.status, s.trained = res["lora"], "ready", time.strftime("%Y-%m-%d %H:%M")
    save(s)
    return s
