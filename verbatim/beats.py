# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Beats and sound effects for voiceover lanes (3.8) — synthesised on the computer, no samples, no licences.

Beats: drum kits built from physical-ish models (pitch-swept sine kicks and toms, band-passed noise snares,
claps from three noise bursts, hats from high-passed noise, a two-headed dholak). Patterns are 16-step grids.
SFX: whoosh, riser, impact, swell, chime, tick, glitch — placed automatically from the voice (paragraph pauses
get a transition, the first word a swell, the last an impact) or anywhere you choose.
"""
from __future__ import annotations

import numpy as np

SR = 48000

STYLES = {  # 16 steps per bar: K kick, S snare, C clap, H closed hat, O open hat, X shaker, T tom, D dha, N dhin
    "Corporate pulse": {"bpm": 104, "swing": 0.0, "bars": ["K...X.X.K.X.C.X.", "K...X.X.K.X.C.XX"], "level": -6},
    "Lo-fi": {"bpm": 82, "swing": 0.18, "bars": ["K..H..K.S.H...H.", "K..H.KK.S.H..H.."], "level": -5, "crackle": True},
    "Hip-hop": {"bpm": 90, "swing": 0.1, "bars": ["K.H.S.HKK.H.S.H.", "K.H.S.H.K.HKS.HO"], "level": -4},
    "Cinematic pulse": {"bpm": 120, "swing": 0.0, "bars": ["T.......T...T...", "T.......T.T.T.T."], "level": -4},
    "Electronic": {"bpm": 122, "swing": 0.0, "bars": ["K.H.K.HOK.H.K.HO", "K.H.K.HOK.H.KCHO"], "level": -6},
    "Indian groove": {"bpm": 96, "swing": 0.08, "bars": ["D..N..N.D..N..N.", "D..N..N.D.DN.NN."], "level": -5},
}

SFX = {"whoosh": "Whoosh", "riser": "Riser", "impact": "Impact", "swell": "Swell", "chime": "Chime",
       "tick": "Tick", "glitch": "Glitch"}
PACKS = {  # what goes where when placed automatically
    "Subtle transitions": {"start": "swell", "break": "whoosh", "end": "chime", "level": -14},
    "Trailer hits": {"start": "riser", "break": "impact", "end": "impact", "level": -10},
    "Tech / UI": {"start": "glitch", "break": "tick", "end": "chime", "level": -16},
}


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.minimum(1.0, t / max(attack, 1e-4))
    return (a * np.exp(-t / max(decay, 1e-4))).astype(np.float32)


def _noise(n, rng):
    return rng.standard_normal(n).astype(np.float32)


def _bp(x, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, len(x)).astype(np.float32)


def _sweep(f0, f1, dur, k=18.0):
    t = np.arange(int(dur * SR)) / SR
    f = f1 + (f0 - f1) * np.exp(-t * k)
    return np.sin(2 * np.pi * np.cumsum(f) / SR).astype(np.float32)


def drum(kind: str, rng) -> np.ndarray:
    if kind == "K":
        x = _sweep(130, 46, 0.45) * _env(int(0.45 * SR), 0.002, 0.16)
        x[:300] += _bp(_noise(300, rng), 1500, 6000) * 0.3
        return x
    if kind == "S":
        n = int(0.25 * SR)
        return _bp(_noise(n, rng), 1200, 8000) * _env(n, 0.001, 0.07) * 0.7 + \
            _sweep(220, 180, 0.25, 30) * _env(n, 0.001, 0.05) * 0.5
    if kind == "C":
        n = int(0.3 * SR)
        x = np.zeros(n, np.float32)
        for k, off in enumerate((0, 0.011, 0.023)):
            i = int(off * SR)
            m = n - i
            x[i:] += _bp(_noise(m, rng), 900, 5000) * _env(m, 0.0005, 0.012 if k < 2 else 0.09)
        return x * 0.8
    if kind in "HO":
        n = int((0.09 if kind == "H" else 0.35) * SR)
        return _bp(_noise(n, rng), 7000, 16000) * _env(n, 0.0005, 0.025 if kind == "H" else 0.12) * 0.45
    if kind == "X":
        n = int(0.12 * SR)
        return _bp(_noise(n, rng), 5000, 12000) * _env(n, 0.02, 0.03) * 0.35
    if kind == "T":
        x = _sweep(150, 70, 0.7, 7) * _env(int(0.7 * SR), 0.003, 0.28)
        return x + _bp(_noise(len(x), rng), 80, 400) * _env(len(x), 0.002, 0.05) * 0.6
    if kind == "D":   # bayan (bass head) with the characteristic pitch glide + daya slap
        x = _sweep(95, 140, 0.5, 6) * _env(int(0.5 * SR), 0.003, 0.22)
        n = int(0.15 * SR)
        x[:n] += _bp(_noise(n, rng), 1500, 5000) * _env(n, 0.001, 0.03) * 0.4
        return x
    if kind == "N":   # daya ring
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        x = (np.sin(2 * np.pi * 520 * t) + 0.5 * np.sin(2 * np.pi * 1040 * t + 0.3)).astype(np.float32)
        return x * _env(n, 0.001, 0.09) * 0.5
    return np.zeros(1, np.float32)


def generate_beats(style: str, seconds: float, bpm: float | None = None, seed: int = 3) -> np.ndarray:
    """(frames, 2) float32 at 48 kHz."""
    st = STYLES.get(style) or STYLES["Corporate pulse"]
    rng = np.random.default_rng(seed)
    bpm = float(bpm or st["bpm"])
    step = 60.0 / bpm / 4
    n = int(seconds * SR)
    out = np.zeros((n + SR, 2), np.float32)
    kit = {k: drum(k, rng) for k in "KSCHOXTDN"}
    pan = {"H": 0.25, "O": 0.25, "X": -0.3, "N": 0.2, "T": -0.1}
    i, t = 0, 0.0
    while t < seconds:
        bar = st["bars"][(i // 16) % len(st["bars"])]
        ch = bar[i % 16]
        if ch != ".":
            jitter = (st["swing"] * step if i % 2 else 0.0) + rng.normal(0, 0.002)
            s = int(max(0.0, t + jitter) * SR)
            x = kit[ch] * (0.85 + 0.15 * rng.random()) * (0.75 if i % 4 else 1.0)
            p = pan.get(ch, 0.0)
            e = min(len(out), s + len(x))
            out[s:e, 0] += x[:e - s] * (1 - max(0, p))
            out[s:e, 1] += x[:e - s] * (1 + min(0, p))
        i += 1
        t = i * step
    out = out[:n]
    if st.get("crackle"):
        c = (rng.random(n) < 0.0009).astype(np.float32) * rng.standard_normal(n).astype(np.float32) * 0.25
        out += _bp(c, 1000, 9000)[:, None] * 0.4
    fade = min(n, int(1.5 * SR))
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
    peak = float(np.abs(out).max() or 1.0)
    return out / peak * 10 ** (st["level"] / 20)


def sfx(kind: str, seed: int = 1) -> np.ndarray:
    """One effect, (frames, 2) float32 at 48 kHz."""
    rng = np.random.default_rng(seed)
    if kind == "whoosh":
        n = int(1.1 * SR)
        x = _noise(n, rng)
        t = np.linspace(0, 1, n)
        X = np.zeros(n, np.float32)
        for k in range(12):          # sweeping band
            lo = 300 + 4000 * np.sin(np.pi * (k + 0.5) / 12) ** 2
            seg = slice(k * n // 12, (k + 1) * n // 12)
            X[seg] = _bp(x, lo, lo * 2.2)[seg]
        env = np.sin(np.pi * t) ** 2
        L = X * env
        return np.stack([L * (1 - t * 0.6), L * (0.4 + t * 0.6)], 1).astype(np.float32)
    if kind == "riser":
        n = int(2.5 * SR)
        t = np.linspace(0, 1, n)
        f = 180 * 2 ** (3 * t)
        tone = np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.5 * np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR)
        x = (tone * 0.4 + _bp(_noise(n, rng), 2000, 12000) * t) * t ** 2
        return np.stack([x, x], 1).astype(np.float32)
    if kind == "impact":
        n = int(2.2 * SR)
        x = _sweep(90, 32, 2.2, 3) * _env(n, 0.002, 0.6) + _bp(_noise(n, rng), 60, 900) * _env(n, 0.001, 0.12)
        return np.stack([x, x], 1).astype(np.float32)
    if kind == "swell":
        n = int(2.0 * SR)
        t = np.linspace(0, 1, n)
        x = sum(np.sin(2 * np.pi * f * np.arange(n) / SR + rng.random() * 6) for f in (220, 277.2, 329.6, 440)) / 4
        x = x * np.sin(np.pi * t / 2) ** 3 * (1 - np.clip((t - 0.9) * 10, 0, 1))
        return np.stack([x, np.roll(x, 300)], 1).astype(np.float32)
    if kind == "chime":
        n = int(2.5 * SR)
        t = np.arange(n) / SR
        x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d) for f, a, d in
                ((1318.5, 1, 2.2), (2637, 0.4, 3.5), (3951, 0.2, 5), (1975.5, 0.3, 2.8)))
        return np.stack([x, np.roll(x, 120)], 1).astype(np.float32) * 0.5
    if kind == "tick":
        n = int(0.08 * SR)
        x = _bp(_noise(n, rng), 2500, 9000) * _env(n, 0.0003, 0.008)
        return np.stack([x, x], 1).astype(np.float32)
    if kind == "glitch":
        n = int(0.6 * SR)
        x = np.zeros(n, np.float32)
        for _ in range(9):
            s = int(rng.random() * n * 0.8)
            m = int(rng.uniform(0.01, 0.05) * SR)
            f = rng.uniform(300, 3000)
            x[s:s + m] += np.sign(np.sin(2 * np.pi * f * np.arange(m) / SR)).astype(np.float32)[:n - s] * 0.3
        return np.stack([x, np.roll(x, 200)], 1)
    raise ValueError(kind)


def auto_sfx(voice: np.ndarray, vsr: int, pack: str, seconds: float) -> np.ndarray:
    """An SFX lane fitted to the voice: transitions in paragraph pauses, a start and an end accent."""
    from .voicelab import speech_spans

    p = PACKS.get(pack) or PACKS["Subtle transitions"]
    out = np.zeros((int(seconds * SR) + 3 * SR, 2), np.float32)
    spans = speech_spans(voice, vsr)

    def place(kind, at, align="start", seed=1):
        x = sfx(kind, seed)
        s = int(at * SR) - (len(x) if align == "end" else len(x) // 2 if align == "mid" else 0)
        s = max(0, s)
        e = min(len(out), s + len(x))
        out[s:e] += x[:e - s]

    if spans:
        first, last = spans[0][0], spans[-1][1]
        place(p["start"], first, "end" if p["start"] in ("riser", "swell") else "start")
        for k, (a, b) in enumerate(zip(spans, spans[1:])):
            gap = b[0] - a[1]
            if gap >= 0.55:
                place(p["break"], (a[1] + b[0]) / 2, "mid", seed=k + 2)
        place(p["end"], last + 0.15, "start", seed=99)
    peak = float(np.abs(out).max() or 1.0)
    return (out[:int(seconds * SR)] / peak * 10 ** (p["level"] / 20)).astype(np.float32)
