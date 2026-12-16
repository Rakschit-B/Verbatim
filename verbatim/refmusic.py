# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Reference tracks (3.8): "make it sound like this".

`analyse()` listens to a song and reports what a producer would note first — tempo, key, energy, brightness,
how much singing there is, dynamics — and turns it into style words for the music engine. The track itself is
also handed to ACE-Step as reference audio (timbre, production and vocal style), or — for "follow closely" —
as a cover source at low strength so its groove and structure carry over under new lyrics and singers.
"""
from __future__ import annotations

import numpy as np

SR = 22050
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def _spec(x: np.ndarray, n: int = 2048, hop: int = 512):
    T = 1 + max(0, len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(T)[:, None]
    return np.abs(np.fft.rfft(x[idx] * np.hanning(n)[None, :], axis=1))   # [T, F]


def tempo(x: np.ndarray, sr: int = SR, hop: int = 512) -> float:
    S = _spec(x, 2048, hop)
    flux = np.maximum(0, np.diff(np.log1p(S * 10), axis=0)).sum(1)
    flux = flux - np.convolve(flux, np.ones(16) / 16, "same")
    flux = np.maximum(flux, 0)
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    fps = sr / hop
    lags = np.arange(len(ac))
    bpm = np.where(lags > 0, 60 * fps / np.maximum(lags, 1), 0)
    ok = (bpm >= 60) & (bpm <= 190)
    if not ok.any():
        return 0.0
    w = ac * ok * np.exp(-0.5 * (np.log2(np.maximum(bpm, 1) / 110) / 0.9) ** 2)   # prefer the usual song range
    best = bpm[int(np.argmax(w))]
    return float(round(best))


def key(x: np.ndarray, sr: int = SR) -> tuple[str, float]:
    S = _spec(x, 8192, 4096)
    f = np.fft.rfftfreq(8192, 1 / sr)
    band = (f > 55) & (f < 2000)
    pc = np.round(12 * np.log2(f[band] / 440.0) + 9).astype(int) % 12
    chroma = np.zeros(12)
    E = (S[:, band] ** 2).sum(0)
    np.add.at(chroma, pc, E)
    chroma = chroma / (chroma.sum() or 1)
    best, score = "", -2.0
    for i in range(12):
        for prof, mode in ((_MAJOR, "major"), (_MINOR, "minor")):
            r = float(np.corrcoef(chroma, np.roll(prof, i))[0, 1])
            if r > score:
                best, score = f"{NOTES[i]} {mode.title()}", r
    return best, score


def analyse(path: str) -> dict:
    from .voicelab import decode

    x = decode(path, SR, 1)[:, 0]
    x = x[: SR * 240]                      # the first four minutes tell us enough
    secs = len(x) / SR
    if secs < 3:
        raise ValueError("The reference is too short — use at least a few seconds of music.")
    bpm = tempo(x)
    k, conf = key(x)
    frames = x[: len(x) // 1024 * 1024].reshape(-1, 1024)
    rms = np.sqrt((frames ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    loud = float(np.percentile(db, 90))
    dyn = float(np.percentile(db, 95) - np.percentile(db, 30))
    S = _spec(x, 2048, 1024)
    f = np.fft.rfftfreq(2048, 1 / SR)
    cent = float((S * f).sum() / (S.sum() or 1))
    voc = float((S[:, (f > 300) & (f < 3400)] ** 2).sum() / ((S ** 2).sum() or 1))
    energy = float(np.clip((loud + 30) / 24, 0, 1))
    words = []
    words.append("slow" if bpm and bpm < 80 else "mid-tempo" if bpm and bpm < 110 else "upbeat" if bpm < 135
                 else "fast, driving")
    words.append("high energy" if energy > 0.7 else "gentle, intimate" if energy < 0.35 else "steady energy")
    words.append("bright, airy production" if cent > 2600 else "warm, dark production" if cent < 1500 else
                 "balanced production")
    words.append("big dynamic build" if dyn > 18 else "consistent, compressed sound")
    words.append("vocal-led" if voc > 0.4 else "instrument-led")
    if "minor" in k.lower():
        words.append("minor-key, emotional")
    return {"bpm": int(bpm) if bpm else 0, "key": k if conf > 0.45 else "", "key_confidence": round(conf, 2),
            "energy": round(energy, 2), "brightness": int(cent), "dynamics_db": round(dyn, 1),
            "vocal_share": round(voc, 2), "seconds": round(secs, 1), "words": words}


def describe(a: dict) -> str:
    bits = []
    if a.get("bpm"):
        bits.append(f"{a['bpm']} BPM")
    if a.get("key"):
        bits.append(a["key"])
    bits += a.get("words", [])
    return " · ".join(bits)
