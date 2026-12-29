# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Natural delivery (3.10): the pauses, breaths and rise-and-fall a person puts into speech.

TTS engines read a whole line in one breath with even spacing. People don't: they stop longer after a full
stop than a comma, hang on an ellipsis, take a breath before a new thought, and their pitch rises and falls
across a sentence. This module

* splits a line into phrases at sentence ends, ellipses, dashes and semicolons, with a pause for each kind
  (``phrases``),
* speaks each phrase on its own and joins them with those pauses, a soft breath before longer ones
  (``assemble``),
* adds intonation: the first phrase a touch brighter, a question lifted at the end, the last phrase settling
  down, with gentle loudness shaping — the "high and low" of a human read (``contour``),
* varies the pace of phrases a little, as people do (``natural_speed``).

Everything is deterministic (same text → same performance) so cached takes stay valid.
"""
from __future__ import annotations

import hashlib
import re

import numpy as np

try:
    from .tts import SAMPLE_RATE as SR
except Exception:  # noqa: BLE001
    SR = 48000

# pause after each kind of break, in seconds (before the "naturalness" scale)
PAUSES = {".": 0.42, "!": 0.40, "?": 0.46, "…": 0.62, "—": 0.30, ";": 0.30, ":": 0.26, "\n": 0.70}
_ABBR = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "no", "rs", "a.m", "p.m",
         "inc", "ltd", "co", "fig", "approx", "dept", "govt", "u.s", "u.k"}
_BREAK = re.compile(r"(\.\.\.+|…)|([.!?।。！？]+)[\"”’)\]]*(?=\s|$)|(\s[—–]\s?|\s--?\s)|(;)|(:)(?=\s)|(\n+)")
MIN_CHARS = 12          # a phrase shorter than this joins the next one (except after … ? !)


def phrases(text: str) -> list[tuple[str, str]]:
    """'Wait... are you sure? Yes.' → [('Wait...', '…'), ('are you sure?', '?'), ('Yes.', '.')]"""
    text = text.strip()
    out: list[list[str]] = []
    start = 0
    for m in _BREAK.finditer(text):
        ell, end, dash, semi, colon, nl = m.groups()
        if end:
            word = re.findall(r"[\w.]+$", text[start:m.start()])
            w = (word[0] if word else "").lower().rstrip(".")
            if end == "." and (w in _ABBR or (len(w) == 1 and w.isalpha())):
                continue                                 # "Mr." "p.m." "A." are not sentence ends
            c = end[0]
            kind = "!" if c in "!！" else "?" if c in "?？" else ("…" if len(end) > 1 and c == "." else ".")
        else:
            kind = "…" if ell else "—" if dash else ";" if semi else ":" if colon else "\n"
        piece = text[start:m.end()].strip() if not dash else text[start:m.start()].strip() + " —"
        start = m.end()
        if not piece.strip(" —"):
            continue
        if out and len(out[-1][0]) < MIN_CHARS and out[-1][1] in (".", "—", ";", ":"):
            out[-1] = [out[-1][0] + " " + piece, kind]
        else:
            out.append([piece, kind])
    rest = text[start:].strip()
    if rest:
        if out and (len(rest) < 4 or (len(out[-1][0]) < MIN_CHARS and out[-1][1] in (".", "—", ";", ":"))):
            out[-1][0] += " " + rest
        else:
            out.append([rest, "."])
    return [(re.sub(r"\s+", " ", t), k) for t, k in out if t]


def _rng(text: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16))


def pause_for(kind: str, emotion: str = "", amount: float = 1.0, text: str = "") -> float:
    p = PAUSES.get(kind, 0.35)
    if emotion in ("calm", "sad", "whisper", "inspiring"):
        p *= 1.2
    elif emotion in ("excited", "angry", "urgent", "happy"):
        p *= 0.8
    jitter = 1.0 + (_rng(text).random() - 0.5) * 0.25        # ±12 %: people are not metronomes
    return float(p * jitter * (0.5 + 0.5 * amount))


def natural_speed(speed: float, idx: int, n: int, text: str, amount: float = 1.0) -> float:
    """Slight pace variation: opening phrase steady, middle a little quicker, last phrase slower."""
    if n <= 1:
        return speed
    pos = idx / (n - 1)
    shape = 1.0 + 0.04 * np.sin(np.pi * pos) - (0.04 if idx == n - 1 else 0.0)
    jitter = 1.0 + (_rng(text + "s").random() - 0.5) * 0.04
    return float(speed * (1.0 + (shape * jitter - 1.0) * amount))


# ------------------------------------------------------------------ breath
def breath(seconds: float = 0.28, level: float = 0.025, seed: int = 0) -> np.ndarray:
    """A soft in-breath: band-limited noise (≈ 500–2 500 Hz, like air through the mouth) with a rise-and-fall
    envelope. Quiet on purpose: heard as life, not as noise."""
    from scipy.signal import butter, sosfilt

    n = int(seconds * SR)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n + 2400).astype(np.float32)
    sos = butter(2, [500, 2500], btype="band", fs=SR, output="sos")
    x = sosfilt(sos, x)[2400:]
    t = np.linspace(0, 1, n, dtype=np.float32)
    env = np.clip(np.sin(np.pi * t ** 0.7), 0, 1) ** 1.5
    x = x * env
    pk = float(np.abs(x).max()) or 1.0
    return (x / pk * level).astype(np.float32)


# ------------------------------------------------------------------ intonation
def shift_pitch(a: np.ndarray, semitones: float) -> np.ndarray:
    """Small pitch shift that keeps the length (resample + WSOLA-ish overlap-add). For ±2 semitones only."""
    if abs(semitones) < 0.05 or len(a) < 2048:
        return a
    from scipy.signal import resample

    r = 2 ** (semitones / 12)
    y = resample(a, max(16, int(len(a) / r))).astype(np.float32)     # pitch × r, length / r
    return _stretch(y, len(a))


def _stretch(y: np.ndarray, n_out: int, win: int = 1024) -> np.ndarray:
    """Overlap-add time stretch to n_out samples, searching each grain for the best-matching offset."""
    hop_out = win // 2
    ratio = len(y) / n_out
    w = np.hanning(win).astype(np.float32)
    out = np.zeros(n_out + win, dtype=np.float32)
    norm = np.zeros(n_out + win, dtype=np.float32)
    prev = None
    for k, o in enumerate(range(0, n_out, hop_out)):
        c = int(o * ratio)
        best = c
        if prev is not None:
            best_s = -1e9
            for d in range(-160, 161, 8):
                s0 = c + d
                if s0 < 0 or s0 + win > len(y):
                    continue
                seg = y[s0:s0 + hop_out]
                sc = float(np.dot(seg, prev))
                if sc > best_s:
                    best_s, best = sc, s0
        best = min(max(0, best), max(0, len(y) - win))
        g = y[best:best + win]
        if len(g) < win:
            g = np.pad(g, (0, win - len(g)))
        out[o:o + win] += g * w
        norm[o:o + win] += w
        prev = y[best + hop_out:best + win] if best + win <= len(y) else None
        if prev is not None and len(prev) < hop_out:
            prev = None
    norm[norm < 1e-3] = 1.0
    return (out / norm)[:n_out]


def contour(a: np.ndarray, kind: str, idx: int, n: int, amount: float = 1.0) -> np.ndarray:
    """The rise and fall: opening phrase +0.6 st, a question rises at its end, the last phrase settles −0.5 st,
    an exclamation gets a little lift. Plus loudness shaping (phrase starts strong, tails relax)."""
    if amount <= 0 or len(a) < SR // 5:
        return a
    a = np.asarray(a, dtype=np.float32)
    st = 0.0
    if idx == 0 and n > 1:
        st += 0.6
    if idx == n - 1 and kind in (".", "\n", "…") and n > 1:
        st -= 0.5
    if kind == "!":
        st += 0.4
    a = shift_pitch(a, st * amount)
    if kind == "?":                     # rise on the last ~35 %
        cut = int(len(a) * 0.65)
        tail = shift_pitch(a[cut:], 1.4 * amount)
        fade = min(len(tail), int(0.04 * SR))
        if fade > 8:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            tail[:fade] = a[cut:cut + fade] * (1 - ramp) + tail[:fade] * ramp
        a = np.concatenate([a[:cut], tail])
    env = np.ones(len(a), dtype=np.float32)
    k = int(len(a) * 0.25)
    env[-k:] = np.linspace(1.0, 1.0 - 0.18 * amount, k)          # tails relax
    return a * env


# ------------------------------------------------------------------ the whole line
def assemble(speak, text: str, speed: float, emotion: str = "", amount: float = 0.7,
             breaths: bool = True, trim=None, pause_scale: float = 1.0) -> np.ndarray:
    """speak(text, speed) → audio for one phrase. Returns the line with natural pauses, breaths and contour."""
    ps = phrases(text)
    if len(ps) <= 1 and amount <= 0:
        return speak(text, speed)
    out: list[np.ndarray] = []
    n = len(ps)
    for i, (t, kind) in enumerate(ps):
        a = speak(t, natural_speed(speed, i, n, t, amount))
        if trim is not None:
            a = trim(a)
        a = contour(a, kind, i, n, amount)
        out.append(np.asarray(a, dtype=np.float32))
        if i < n - 1:
            p = pause_for(kind, emotion, amount, t) * float(np.clip(pause_scale, 0.5, 2.5))
            gap = np.zeros(int(p * SR), dtype=np.float32)
            if breaths and p >= 0.38 and emotion != "whisper":
                b = breath(min(0.32, p * 0.6), seed=i + len(t))
                s0 = max(0, len(gap) - len(b) - int(0.05 * SR))
                gap[s0:s0 + len(b)] += b
            out.append(gap)
    return np.concatenate(out) if out else np.zeros(0, np.float32)
