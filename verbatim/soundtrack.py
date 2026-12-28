# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Extract Audio (3.8): pull the sound out of any video, and split it into lanes.

* Full audio — the soundtrack exactly as it is, as WAV (lossless) and MP3.
* Dialogue / Music / Effects — TIGER-DnR (JusperLee/TIGER, Apache-2.0 weights, the 7.3 MB int8 ONNX export by
  audiojs/neural-separate). Trained on Divide-and-Remaster: film and TV soundtracks. Median SNR 12.7 / 10.2 / 8.0 dB.
* Vocals / Instrumental — UVR MDX-Net (already in VERBATIM), best for songs.

The TIGER pipeline matches TIGERDNR.wav_chunk_inference as ported by audiojs: mono 44.1 kHz, STFT n 2048 hop 512
periodic Hann, unnormalised, centred (reflect); 12 s segments (1034 frames) every 4 s; the input zero-padded by 8 s
at each end; segment outputs summed and divided by the number of segments covering each sample (three).
Output planes: [dialogue re, dialogue im, music re, music im, effects re, effects im].
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np

from .audio import ffmpeg_path

SR = 44100
N_FFT, HOP = 2048, 512
SEG, FRAMES = 529200, 1034
STEP = SEG // 3
STEMS = ("dialogue", "music", "effects")
TIGER_FILE = "tiger.int8.onnx"
TIGER_SHA = "2189859ac7e89cf4d9d284c6f393e737aaa2b3233ed7ee424ad622012bce7bca"
TIGER_URL = ("https://huggingface.co/audiojs/tiger-dnr/resolve/1c959ab7ff8794dc5663b104ba301687ab95d2ab/"
             + TIGER_FILE)
TIGER_MB = 7

LABELS = {
    "full": "Full soundtrack",
    "dialogue": "Dialogue / voice-over",
    "music": "Music",
    "effects": "Sound effects & ambience",
    "vocals": "Vocals (songs)",
    "instrumental": "Instrumental (songs)",
    "drums": "Drums",
    "bass": "Bass",
    "other": "Other instruments",
    "vocals4": "Vocals (4-stem)",
}


def _flags() -> int:
    return 0x08000000 if os.name == "nt" else 0


def _ff(args: list[str]) -> tuple[int, str]:
    p = subprocess.run([ffmpeg_path(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True, errors="replace", creationflags=_flags())
    return p.returncode, p.stderr


def audio_streams(path: str | Path) -> list[str]:
    """Descriptions of the audio streams in a media file ([] = the file has no sound)."""
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostdin", "-i", str(path)], capture_output=True, text=True,
                       errors="replace", creationflags=_flags())
    return [ln.strip() for ln in p.stderr.splitlines() if "Audio:" in ln and "Stream #" in ln]


NO_SOUND = ("This video has no sound track, so there is nothing to extract or transcribe. (A Mac screen recording "
            "only records sound when you pick a microphone under Options before you start.)")


def decode(path: str | Path, sr: int = SR, channels: int = 2) -> np.ndarray:
    """(frames, channels) float32."""
    if not audio_streams(path):
        raise RuntimeError(NO_SOUND)
    r = subprocess.run([ffmpeg_path(), "-nostdin", "-loglevel", "error", "-i", str(path), "-vn", "-sn", "-dn",
                        "-ac", str(channels), "-ar", str(sr), "-f", "f32le", "-"], capture_output=True,
                       creationflags=_flags())
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"Could not read the sound in {Path(path).name}: "
                           f"{r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, channels).copy()


# ------------------------------------------------------------------ STFT (torch.stft centre=True compatible)

def _hann(n: int) -> np.ndarray:
    return (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)).astype(np.float64)  # periodic


def _win(n: int, kind: str = "hann") -> np.ndarray:
    return np.ones(n) if kind == "ones" else _hann(n)


def stft(x: np.ndarray, n: int = N_FFT, hop: int = HOP, window: str = "hann") -> np.ndarray:
    """Complex [F, T]; T = 1 + len(x) // hop."""
    pad = n // 2
    xp = np.pad(x.astype(np.float64), pad, mode="reflect")
    T = 1 + len(x) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(T)[:, None]
    frames = xp[idx] * _win(n, window)[None, :]
    return np.fft.rfft(frames, axis=1).T


def istft(Z: np.ndarray, length: int, n: int = N_FFT, hop: int = HOP, window: str = "hann") -> np.ndarray:
    F, T = Z.shape
    w = _win(n, window)
    frames = np.fft.irfft(Z.T, n=n, axis=1) * w[None, :]
    out = np.zeros((T - 1) * hop + n)
    env = np.zeros_like(out)
    for t in range(T):
        out[t * hop:t * hop + n] += frames[t]
        env[t * hop:t * hop + n] += w * w
    pad = n // 2
    out = out[pad:pad + length]
    env = env[pad:pad + length]
    return out / np.where(env > 1e-11, env, 1.0)


# ------------------------------------------------------------------ TIGER-DnR

def tiger_model(progress=None) -> Path:
    from .download import fetch
    from .platform_info import models_dir, resource_root

    b = resource_root() / "models" / "separation" / TIGER_FILE
    if b.exists():
        return b
    p = models_dir() / "separation" / TIGER_FILE
    if not p.exists():
        fetch(TIGER_URL, p, progress, "dialogue / music / effects model")
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if h != TIGER_SHA:
            p.unlink(missing_ok=True)
            raise RuntimeError("The dialogue / music / effects model did not download correctly — try again.")
    return p


def tiger_ready() -> bool:
    from .platform_info import models_dir, resource_root

    return any((d / "separation" / TIGER_FILE).exists() for d in (resource_root() / "models", models_dir()))


_SESS: dict = {}


def _session(path: Path):
    import onnxruntime as ort

    key = str(path)
    if key not in _SESS:
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, min(8, os.cpu_count() or 2))
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        _SESS[key] = ort.InferenceSession(key, so, providers=["CPUExecutionProvider"])
    return _SESS[key]


def _segment(sess, seg: np.ndarray) -> np.ndarray:
    """One 12 s mono segment → (3, SEG) stems."""
    Z = stft(seg)  # [1025, 1034]
    spec = np.stack([Z.real, Z.imag])[None].astype(np.float32)
    name = sess.get_inputs()[0].name
    out = sess.run(None, {name: spec})[0][0]  # [6, F, T]
    return np.stack([istft(out[2 * s] + 1j * out[2 * s + 1], SEG) for s in range(3)])


def separate_dme(mono: np.ndarray, model: Path | None = None, progress=None, session=None) -> dict:
    """Mono 44.1 kHz → {'dialogue','music','effects'} float32 arrays of the same length."""
    sess = session or _session(model or tiger_model(progress))
    N = len(mono)
    border = SEG - STEP
    x = np.concatenate([np.zeros(border, np.float32), mono.astype(np.float32), np.zeros(border, np.float32)])
    M = len(x)
    starts = []
    s = 0
    while True:
        starts.append(s)
        if s + SEG >= M:
            break
        s += STEP
    acc = np.zeros((3, M))
    wsum = np.zeros(M)
    t0 = time.time()
    for k, st in enumerate(starts):
        ln = min(SEG, M - st)
        seg = np.zeros(SEG, np.float32)
        seg[:ln] = x[st:st + ln]
        if np.abs(seg).max() < 1e-6:
            wsum[st:st + ln] += 1
        else:
            y = _segment(sess, seg)
            acc[:, st:st + ln] += y[:, :ln]
            wsum[st:st + ln] += 1
        if progress:
            done = (k + 1) / len(starts)
            left = (time.time() - t0) / done * (1 - done)
            progress(done, f"Separating dialogue, music and effects: part {k + 1} of {len(starts)}"
                           + (f" · about {left / 60:.0f} min left" if left > 90 else ""))
    acc /= np.maximum(wsum, 1)[None]
    acc = acc[:, border:border + N]
    return {name: acc[i].astype(np.float32) for i, name in enumerate(STEMS)}


# ------------------------------------------------------------------ 3.10: any "complex spectrogram" separator
# A faithful port of audiojs/neural-separate's separateComplex (itself checked against the PyTorch originals):
# Music-Source-Separation-Training's demix() segments with linear fades, reflect padding, input standardisation.

PRESETS = {
    "mel-roformer": {"label": "Mel-Band RoFormer (vocals, best)", "file": "mel-roformer.fp16.onnx",
                     "repo": "audiojs/mel-roformer", "rev": "c1aba02c00a0bee852d6754fe6ede8164f90a4b3",
                     "sha256": "adcbbb826f12453fbb86652b503242d565a9c81cdef1bca2fe0e54752eba91ef",
                     "sources": ["vocals"], "n": 2048, "hop": 441, "window": "hann", "normalized": False,
                     "segment": 352800, "frames": 801, "step": 0.5, "fade": 0.1, "pad": "reflect",
                     "standardize": True, "mono": False, "licence": "MIT"},
    "scnet": {"label": "SCNet (drums, bass, other, vocals)", "file": "scnet.int8.onnx", "repo": "audiojs/scnet",
              "rev": "e71bcdb42bce1d62b7fae25ba90fcbcf90f73f46",
              "sha256": "98228931494151762a1c4ab1ec7899a894b1f81fd4a509921a9d2f9bacc50845",
              "sources": ["drums", "bass", "other", "vocals"], "n": 4096, "hop": 1024, "window": "ones",
              "normalized": True, "segment": 485100, "frames": 476, "step": 0.25, "fade": 0.1, "pad": "reflect",
              "standardize": True, "mono": False, "licence": "MIT"},
}


def preset_model(name: str, progress=None) -> Path:
    from .download import fetch
    from .platform_info import models_dir, resource_root

    p = PRESETS[name]
    for d in (resource_root() / "models" / "separation", models_dir() / "separation"):
        if (d / p["file"]).exists():
            return d / p["file"]
    dest = models_dir() / "separation" / p["file"]
    fetch(f"https://huggingface.co/{p['repo']}/resolve/{p['rev']}/{p['file']}", dest, progress, p["label"])
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    if h.hexdigest() != p["sha256"]:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"{p['label']} did not download correctly — try again.")
    return dest


def separate_complex(channels: np.ndarray, sess, p: dict, progress=None) -> dict:
    """channels (C, N) at 44.1 kHz → {source: (C, N)}."""
    n, hop, win = p["n"], p["hop"], p.get("window", "hann")
    scale = 1 / np.sqrt(n) if p.get("normalized") else 1.0
    C, N = channels.shape
    x = channels.astype(np.float64)
    std = 1.0
    if p.get("standardize", True):
        mono = x.mean(0)
        std = float(mono.std(ddof=1) if N > 1 else 1.0) + 1e-8
        x = (x - mono.mean()) / std
    T, L = p["frames"], p["segment"]
    step = max(1, int(L * p.get("step", 0.25)))
    zero = p.get("pad") == "zero"
    border = L - step
    wide = border > 0 and (zero or N > 2 * border)
    if wide:
        x = np.pad(x, ((0, 0), (border, border)), mode="constant" if zero else "reflect")
    M = x.shape[1]
    fade = int(L * p.get("fade", 0.1))
    starts, s0 = [], 0
    while True:
        starts.append(s0)
        if s0 + L >= M:
            break
        s0 += step
    sources = p["sources"]
    acc = np.zeros((len(sources), C, M))
    wsum = np.zeros(M)
    pad_len = max(L, (T - 1) * hop)
    name = sess.get_inputs()[0].name
    chans = [[c] for c in range(C)] if p.get("mono") else [list(range(C))]
    for k, st in enumerate(starts):
        ln = min(L, M - st)
        seg = np.zeros((C, L))
        seg[:, :ln] = x[:, st:st + ln]
        if ln < L and not zero and ln > L / 2:      # past the end: mirror the segment's own audio
            i = np.arange(ln, L)
            per = 2 * (ln - 1)
            i = i % per
            seg[:, ln:] = x[:, st:st + ln][:, np.where(i < ln, i, per - i)]
        out = np.zeros((len(sources), C, L))
        for group in chans:
            spec = []
            for c in group:
                xs = np.zeros(pad_len)
                xs[:L] = seg[c]
                Z = stft(xs, n, hop, win)[:, :T] * scale
                spec += [Z.real, Z.imag]
            y = sess.run(None, {name: np.stack(spec)[None].astype(np.float32)})[0][0]
            G = len(group)
            for si in range(len(sources)):
                for gi, c in enumerate(group):
                    b = 2 * (si * G + gi)
                    out[si, c] = istft((y[b] + 1j * y[b + 1]) / scale, L, n, hop, win)
        w = np.ones(ln)
        if k > 0 and fade:
            w[:min(fade, ln)] = np.minimum(w[:min(fade, ln)], np.arange(min(fade, ln)) / max(1, fade - 1))
        if k < len(starts) - 1 and fade:
            i0 = L - fade
            idx = np.arange(ln)
            tail = idx >= i0
            w[tail] = np.minimum(w[tail], (L - 1 - idx[tail]) / max(1, fade - 1))
        acc[:, :, st:st + ln] += out[:, :, :ln] * w
        wsum[st:st + ln] += w
        if progress:
            progress((k + 1) / len(starts), f"Separating: part {k + 1} of {len(starts)}")
    acc = acc / np.maximum(wsum, 1e-8)
    off = border if wide else 0
    acc = acc[:, :, off:off + N] * std
    return {name_: acc[i].astype(np.float32) for i, name_ in enumerate(sources)}


def separate_preset(mix: np.ndarray, name: str, progress=None, model: Path | None = None, session=None) -> dict:
    """mix (frames, 2) at 44.1 kHz → {source: (frames, 2)}."""
    sess = session or _session(model or preset_model(name, progress))
    res = separate_complex(mix.T, sess, PRESETS[name], progress)
    return {k: v.T for k, v in res.items()}


# ------------------------------------------------------------------ the add-on

def _write(path: Path, a: np.ndarray, sr: int = SR):
    import wave

    if a.ndim == 1:
        a = a[:, None]
    pcm = (np.clip(a, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _mp3(wav: Path, title: str) -> Path | None:
    mp3 = wav.with_suffix(".mp3")
    code, _ = _ff(["-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "320k", "-metadata", f"title={title}", str(mp3)])
    return mp3 if code == 0 and mp3.exists() else None


def out_folder(output_dir: str | Path, media: str | Path) -> Path:
    d = Path(output_dir) / "Extracted Audio" / Path(media).stem
    d.mkdir(parents=True, exist_ok=True)
    return d


def extract(media: str | Path, output_dir: str | Path, parts=("full", "dme"), stereo: bool = False,
            progress=None, best_vocals: bool = False, section: tuple | None = None) -> dict:
    """Run the add-on. `parts`: 'full', 'dme' (dialogue/music/effects), 'songs' (vocals/instrumental).

    Returns {"folder", "files": {key: {"wav", "mp3"}}, "seconds"}; recorded in <folder>/extract.json."""
    media = Path(media)
    if not audio_streams(media):
        raise RuntimeError(NO_SOUND)
    folder = out_folder(output_dir, media)
    if section:                                   # 3.10: only the chosen part of the file
        a, b = float(section[0]), float(section[1])
        cut = folder / f"{media.stem} — {_hms(a)}–{_hms(b)}.wav"
        code, err = _ff(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(media), "-vn", "-c:a", "pcm_s24le", "-ar",
                         "48000", str(cut)])
        if code != 0:
            raise RuntimeError("Could not cut the section: " + err[-200:])
        media = cut
    files: dict = {}
    say = progress or (lambda f, m: None)

    def stage(lo, hi):
        return lambda f, m: say(lo + (hi - lo) * max(0.0, min(1.0, f)), m)

    say(0.01, "Reading the sound track…")
    if "full" in parts:
        wav = folder / f"{media.stem} — full audio.wav"
        code, err = _ff(["-i", str(media), "-vn", "-sn", "-dn", "-c:a", "pcm_s24le", "-ar", "48000", str(wav)])
        if code != 0:
            raise RuntimeError("Could not copy the sound track: " + err[-300:])
        files["full"] = {"wav": str(wav), "mp3": str(_mp3(wav, media.stem) or "")}
    mix = decode(media, SR, 2)
    secs = len(mix) / SR
    plan = [p for p in ("dme", "stems4", "songs") if p in parts]
    span = {p: (0.05 + 0.93 * i / max(1, len(plan)), 0.05 + 0.93 * (i + 1) / max(1, len(plan)))
            for i, p in enumerate(plan)}
    if "dme" in parts:
        lo, hi = span["dme"]
        model = tiger_model(stage(lo, lo + 0.02))
        if stereo:
            l_ = separate_dme(mix[:, 0], model, stage(lo, (lo + hi) / 2))
            r_ = separate_dme(mix[:, 1], model, stage((lo + hi) / 2, hi))
            stems = {k: np.stack([l_[k], r_[k]], 1) for k in STEMS}
        else:
            stems = separate_dme(mix.mean(1), model, stage(lo, hi))
        for k in STEMS:
            wav = folder / f"{media.stem} — {k}.wav"
            _write(wav, stems[k])
            files[k] = {"wav": str(wav), "mp3": str(_mp3(wav, f"{media.stem} — {k}") or "")}
    if "stems4" in parts:
        lo, hi = span["stems4"]
        st4 = separate_preset(mix, "scnet", stage(lo, hi))
        for k, a in st4.items():
            key = "vocals4" if k == "vocals" else k
            wav = folder / f"{media.stem} — {k}.wav"
            _write(wav, a)
            files[key] = {"wav": str(wav), "mp3": str(_mp3(wav, f"{media.stem} — {k}") or "")}
    if "songs" in parts:
        from .voicelab import separate

        lo, hi = span["songs"]
        if best_vocals:
            voice = separate_preset(mix, "mel-roformer", stage(lo, hi))["vocals"]
            inst = mix - voice
        else:
            voice, inst = separate(mix, SR, stage(lo, hi))
        for k, a in (("vocals", voice), ("instrumental", inst)):
            wav = folder / f"{media.stem} — {k}.wav"
            _write(wav, a)
            files[k] = {"wav": str(wav), "mp3": str(_mp3(wav, f"{media.stem} — {k}") or "")}
    rec = {"media": str(media), "folder": str(folder), "files": files, "seconds": secs, "made": time.time(),
           "stereo": stereo}
    (folder / "extract.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    say(1.0, "Extracted")
    return rec


def _hms(t: float) -> str:
    t = int(t)
    return f"{t // 3600:d}.{t % 3600 // 60:02d}.{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}.{t % 60:02d}"


def estimate_minutes(seconds: float, parts=("full", "dme"), stereo: bool = False) -> float:
    """Rough CPU time: TIGER runs about 2x real time per pass on a laptop CPU; UVR about 0.3x."""
    m = 0.0
    if "dme" in parts:
        m += seconds * 3 / 2 / 60 * (2 if stereo else 1) / 2.5
    if "songs" in parts:
        m += seconds * 0.3 / 60
    if "stems4" in parts:
        m += seconds * 1.5 / 60
    return max(0.2, m)


def history(output_dir: str | Path) -> list[dict]:
    root = Path(output_dir) / "Extracted Audio"
    out = []
    for f in sorted(root.glob("*/extract.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out
