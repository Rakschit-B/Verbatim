# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Lane mixer (3.8): a voiceover is now a small multitrack session — Voice, Music, Beats, SFX.

Each lane is its own audio file with its own level, mute, offset and ducking. Replacing or re-generating one lane
never touches the others; the mix is re-rendered from the lanes in a second or two. A session lives in
<voiceover folder>/session.json; stems are exported next to it.
"""
from __future__ import annotations

import json
import os
import subprocess
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SR = 48000
KINDS = ("voice", "music", "beats", "sfx")
LABEL = {"voice": "Voice", "music": "Music", "beats": "Beats", "sfx": "SFX"}
DEFAULT_GAIN = {"voice": 0.0, "music": -2.0, "beats": -4.0, "sfx": -3.0}


@dataclass
class Lane:
    kind: str
    file: str = ""
    gain_db: float = 0.0
    mute: bool = False
    offset: float = 0.0          # seconds (positive = later)
    duck: bool = True            # dip under the voice
    source: str = ""             # how it was made: "HD voice …", "Bed: Warm & hopeful", "File: x.mp3"
    loop: bool = False


@dataclass
class Session:
    folder: str
    title: str = "Voiceover"
    lanes: list = field(default_factory=list)
    duck_db: float = -12.0       # how far ducked lanes dip under speech
    tail: float = 3.0            # music tail after the last word (s)
    target_lufs: float = -16.0

    def lane(self, kind: str) -> Lane | None:
        return next((x for x in self.lanes if x.kind == kind), None)

    def set_lane(self, kind: str, file: str, source: str = "", **kw) -> Lane:
        ln = self.lane(kind)
        if ln is None:
            ln = Lane(kind, gain_db=DEFAULT_GAIN.get(kind, 0.0), duck=kind in ("music", "beats"),
                      loop=kind == "beats")
            self.lanes.append(ln)
            self.lanes.sort(key=lambda x: KINDS.index(x.kind) if x.kind in KINDS else 9)
        ln.file, ln.source = file, source or Path(file).name
        for k, v in kw.items():
            setattr(ln, k, v)
        return ln

    def remove(self, kind: str):
        self.lanes = [x for x in self.lanes if x.kind != kind]

    @property
    def path(self) -> Path:
        return Path(self.folder) / "session.json"

    def save(self):
        Path(self.folder).mkdir(parents=True, exist_ok=True)
        d = asdict(self)
        self.path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, folder) -> "Session":
        d = json.loads((Path(folder) / "session.json").read_text(encoding="utf-8"))
        d["lanes"] = [Lane(**x) for x in d.get("lanes", [])]
        return cls(**d)


def _flags():
    return 0x08000000 if os.name == "nt" else 0


def decode(path: str | Path, sr: int = SR) -> np.ndarray:
    from .audio import ffmpeg_path

    r = subprocess.run([ffmpeg_path(), "-nostdin", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "2", "-ar",
                        str(sr), "-f", "f32le", "-"], capture_output=True, creationflags=_flags())
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"Could not read {Path(path).name}")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2).copy()


def write(path: Path, a: np.ndarray, sr: int = SR):
    import wave

    pcm = (np.clip(a, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(a.shape[1] if a.ndim > 1 else 1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def speech_envelope(voice: np.ndarray, sr: int = SR, attack: float = 0.06, release: float = 0.6) -> np.ndarray:
    """0..1 per sample: 1 while someone is speaking (with attack/release so music breathes, never pumps)."""
    mono = voice.mean(1) if voice.ndim > 1 else voice
    hop = int(0.02 * sr)
    n = len(mono) // hop + 1
    pad = np.pad(mono, (0, n * hop - len(mono)))
    rms = np.sqrt((pad.reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    thr = max(-45.0, np.percentile(db, 90) - 28) if len(db) else -45.0
    on = (db > thr).astype(np.float32)
    # bridge short gaps (< 250 ms) so music does not jump up between words
    gap = int(0.25 / 0.02)
    idx = np.where(on > 0)[0]
    for a, b in zip(idx, idx[1:]):
        if 1 < b - a <= gap:
            on[a:b] = 1
    env = np.zeros(n, np.float32)
    ka, kr = 1 - np.exp(-0.02 / attack), 1 - np.exp(-0.02 / release)
    v = 0.0
    for i, x in enumerate(on):
        v += (x - v) * (ka if x > v else kr)
        env[i] = v
    return np.repeat(env, hop)[:len(mono)]


def _fit(a: np.ndarray, n: int, loop: bool, offset: int) -> np.ndarray:
    out = np.zeros((n, 2), np.float32)
    if len(a) == 0:
        return out
    if loop and len(a) < n:
        reps = int(np.ceil(n / len(a))) + 1
        a = np.concatenate([a] * reps)
    s = max(0, offset)
    src = a[max(0, -offset):]
    m = min(n - s, len(src))
    if m > 0:
        out[s:s + m] = src[:m]
    return out


def render(sess: Session, progress=None) -> dict:
    """Mix the lanes → {"mix_wav", "mix_mp3", "stems": {kind: wav}, "duration"}. Stems are post-fader."""
    say = progress or (lambda f, m: None)
    say(0.05, "Reading the lanes…")
    data = {}
    for ln in sess.lanes:
        if ln.file and Path(ln.file).exists():
            data[ln.kind] = decode(ln.file)
    voice = data.get("voice")
    vl = sess.lane("voice")
    v_off = int((vl.offset if vl else 0) * SR)
    if voice is not None:
        n = len(voice) + max(0, v_off) + int(sess.tail * SR)
    else:
        n = max((len(a) for a in data.values()), default=SR)
    env = None
    if voice is not None:
        env = _fit(voice, n, False, v_off)
        env = speech_envelope(env)
    mix = np.zeros((n, 2), np.float32)
    folder = Path(sess.folder)
    stems: dict = {}
    for i, ln in enumerate(sess.lanes):
        if ln.kind not in data:
            continue
        say(0.1 + 0.6 * i / max(1, len(sess.lanes)), f"Mixing {LABEL.get(ln.kind, ln.kind)}…")
        a = _fit(data[ln.kind], n, ln.loop, int(ln.offset * SR))
        g = 10 ** (ln.gain_db / 20)
        if ln.duck and env is not None and ln.kind != "voice":
            a = a * (10 ** (sess.duck_db * env / 20))[:, None]
        if ln.kind != "voice":   # music, beats and SFX end with a fade after the last word
            f = min(n, int(sess.tail * SR))
            a[-f:] *= np.linspace(1, 0, f, dtype=np.float32)[:, None]
        a = a * g
        st = folder / f"stem — {ln.kind}.wav"
        write(st, a)
        stems[ln.kind] = str(st)
        if not ln.mute:
            mix += a
    peak = float(np.abs(mix).max() or 1.0)
    if peak > 0.98:
        mix *= 0.98 / peak
    raw = folder / "mix (raw).wav"
    write(raw, mix)
    say(0.8, "Mastering (loudness, true-peak)…")
    safe = sess.title.replace("/", " ").strip() or "Voiceover"
    wav = folder / f"{safe} — mix.wav"
    mp3 = folder / f"{safe} — mix.mp3"
    from .audio import ffmpeg_path

    ln_f = f"loudnorm=I={sess.target_lufs}:TP=-1.5:LRA=11"
    ok = subprocess.run([ffmpeg_path(), "-nostdin", "-loglevel", "error", "-y", "-i", str(raw), "-af", ln_f,
                         "-ar", str(SR), "-c:a", "pcm_s16le", str(wav)], capture_output=True,
                        creationflags=_flags()).returncode == 0
    if not ok:
        raw.replace(wav)
    subprocess.run([ffmpeg_path(), "-nostdin", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "libmp3lame",
                    "-b:a", "320k", "-metadata", f"title={sess.title}", str(mp3)], capture_output=True,
                   creationflags=_flags())
    raw.unlink(missing_ok=True)
    sess.save()
    say(1.0, "Mixed")
    return {"mix_wav": str(wav), "mix_mp3": str(mp3) if mp3.exists() else "", "stems": stems, "duration": n / SR}


def stems_zip(sess: Session) -> Path:
    z = Path(sess.folder) / f"{sess.title.replace('/', ' ')} — stems.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(Path(sess.folder).glob("stem — *.wav")):
            zf.write(f, f.name)
        zf.write(sess.path, "session.json")
    return z
