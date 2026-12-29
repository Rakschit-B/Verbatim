# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Delivery styles (3.11): how a performer *paces* a read — never who they are.

A delivery style is a dozen numbers measured from a recording:

* articulation rate (syllables per second while speaking — language-independent, from syllable nuclei),
* how often and how long they pause, and how long they speak between pauses,
* pitch range and movement (in semitones, so it does not encode the voice itself),
* how phrases end (falling / held / rising),
* loudness dynamics.

No audio, voice print or timbre is kept, so a style can be applied to any voice you are allowed to use
(your own, a consented team voice, a designed voice, a stock voice). VERBATIM then shapes the read to match:
the HD engines get an acting note built from the numbers, pauses are timed from the style's own
distribution, and the pace is corrected to the style's rate after synthesis.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SR = 16000
HOP = 160                     # 10 ms


@dataclass
class Style:
    id: str
    name: str
    description: str = ""
    language: str = ""
    rate: float = 4.2               # syllables per second of speech
    pauses_per_min: float = 14.0
    pause_med: float = 0.45         # s, typical pause
    pause_long: float = 0.95        # s, 90th percentile pause (paragraph / dramatic)
    phrase_med: float = 2.6         # s of speech between pauses
    f0_range: float = 7.0           # semitones, 10th–90th percentile
    f0_move: float = 2.2            # semitones, typical movement within a phrase
    final_fall: float = 0.6         # share of phrases that end falling
    dynamics: float = 6.0           # dB, spread of phrase loudness
    silence_share: float = 0.18     # share of time silent
    instruct: str = ""              # acting note for the HD engines
    voice_hint: str = ""            # a description to design a matching (original) voice
    builtin: bool = False
    source: str = ""                # where it was learned (file name only)

    def to_dict(self):
        return asdict(self)


# ------------------------------------------------------------------ measurements
def _frames(x: np.ndarray, n: int, hop: int) -> np.ndarray:
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    k = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(k)[:, None]
    return x[idx]


def intensity_db(x: np.ndarray) -> np.ndarray:
    f = _frames(x, 400, HOP)                                       # 25 ms windows
    return 10 * np.log10(np.mean(f * f, 1) + 1e-10)


def yin_f0(x: np.ndarray, fmin: float = 60.0, fmax: float = 420.0, thr: float = 0.15) -> np.ndarray:
    """Pitch per 10 ms (Hz, 0 = unvoiced). Vectorised YIN on 40 ms frames."""
    n = 640
    tmax = int(SR / fmin)
    tmin = int(SR / fmax)
    f = _frames(x, n + tmax, HOP).astype(np.float64)
    f = f - f.mean(1, keepdims=True)
    out = np.zeros(len(f))
    step = 2048
    for s in range(0, len(f), step):
        blk = f[s:s + step]
        F = np.fft.rfft(blk, 2 * (n + tmax), axis=1)
        acf = np.fft.irfft(F * np.conj(np.fft.rfft(blk[:, :n], 2 * (n + tmax), axis=1)), axis=1)[:, :tmax + 1]
        sq = np.cumsum(np.pad(blk * blk, ((0, 0), (1, 0))), 1)
        e0 = sq[:, n] - sq[:, 0]
        taus = np.arange(tmax + 1)
        etau = sq[:, taus + n] - sq[:, taus]
        d = e0[:, None] + etau - 2 * acf
        d[:, 0] = 0
        cm = np.cumsum(d[:, 1:], 1)
        dp = np.ones_like(d)
        dp[:, 1:] = d[:, 1:] * np.arange(1, tmax + 1) / np.maximum(cm, 1e-12)
        sub = dp[:, tmin:]
        below = sub < thr
        has = below.any(1)
        first = np.argmax(below, 1)
        for i in np.nonzero(has)[0]:          # walk to the local minimum after the first dip
            t = first[i]
            while t + 1 < sub.shape[1] and sub[i, t + 1] < sub[i, t]:
                t += 1
            if 0 < t < sub.shape[1] - 1:
                a, b, c = sub[i, t - 1], sub[i, t], sub[i, t + 1]
                den = a - 2 * b + c
                t = t + (0.5 * (a - c) / den if abs(den) > 1e-12 else 0)
            out[s + i] = SR / (t + tmin)
    out[(out < fmin) | (out > fmax)] = 0
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def measure(x: np.ndarray, sr: int = SR) -> dict:
    """Mono speech (ideally music removed) → the numbers of a Style."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(1)
    if sr != SR:
        from scipy.signal import resample_poly

        g = np.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    db = intensity_db(x)
    if len(db) < 100:
        raise ValueError("The recording is too short to learn a delivery from (need ~10 s of speech).")
    top = np.percentile(db, 97)
    floor = np.percentile(db, 8)
    thr = max(top - 32.0, floor + 9.0)
    speech = db > thr
    f0_all = yin_f0(x)[:len(db)]
    f0_all = np.pad(f0_all, (0, max(0, len(db) - len(f0_all))))[:len(db)]
    voiced_f = (f0_all > 0).astype(float)
    # close tiny gaps (< 120 ms) and drop blips (< 60 ms)
    for a, b in _runs(~speech):
        if b - a < 12:
            speech[a:b] = True
    for a, b in _runs(speech):
        if b - a < 6 or voiced_f[a:b].mean() < 0.03:     # blips, and stretches with no voice at all (noise)
            speech[a:b] = False
    runs = _runs(speech)
    if not runs:
        raise ValueError("No speech found in the recording.")
    first, last = runs[0][0], runs[-1][1]
    pauses = [(b - a) / 100 for a, b in _runs(~speech[first:last]) if (b - a) >= 15]
    phrases = [(b - a) / 100 for a, b in runs if (b - a) >= 20]
    speech_s = float(speech[first:last].sum()) / 100
    total_s = (last - first) / 100
    f0 = f0_all
    voiced = (f0 > 0) & speech
    st = np.where(voiced, 12 * np.log2(np.maximum(f0, 1) / 100.0), np.nan)
    vals = st[voiced]
    if len(vals) < 50:
        raise ValueError("Not enough voiced speech to measure pitch.")
    med = np.median(vals)
    vals = vals[np.abs(vals - med) < 12]                              # drop octave errors
    rng = float(np.percentile(vals, 90) - np.percentile(vals, 10))
    # syllable nuclei: peaks of the voice-band envelope, voiced, prominent by 1.5 dB (de Jong & Wempe style).
    # Calibrated on read speech with known syllable counts (the detector finds ~85 % of syllables).
    from scipy.signal import butter, find_peaks, sosfiltfilt

    y = sosfiltfilt(butter(2, [150, 4000], btype="band", fs=SR, output="sos"), x)
    e = _frames(y, 320, HOP)
    vb = np.convolve(10 * np.log10((e * e).mean(1) + 1e-10), np.ones(3) / 3, "same")[:len(db)]
    pk, _ = find_peaks(vb, prominence=1.5, distance=6, height=np.percentile(vb, 97) - 25)
    syl = sum(1 for i in pk if i < len(f0) and f0[max(0, i - 2):i + 3].max() > 0) / 0.85
    rate = syl / max(speech_s, 1e-3)
    moves, falls, ends = [], 0, 0
    loud = []
    for a, b in runs:
        if b - a < 30:
            continue
        seg = st[a:b]
        v = seg[~np.isnan(seg)]
        if len(v) < 15:
            continue
        v = v[np.abs(v - med) < 12]
        if len(v) < 15:
            continue
        moves.append(float(np.percentile(v, 90) - np.percentile(v, 10)))
        tail = v[-max(5, len(v) // 5):]
        body = v[:-len(tail)] if len(v) > len(tail) else v
        ends += 1
        falls += int(np.median(tail) < np.median(body) - 0.5)
        loud.append(float(np.mean(db[a:b])))
    return {
        "rate": round(float(rate), 2),
        "pauses_per_min": round(float(len(pauses) / max(total_s / 60, 1e-3)), 1),
        "pause_med": round(float(np.median(pauses)) if pauses else 0.4, 2),
        "pause_long": round(float(np.percentile(pauses, 90)) if pauses else 0.9, 2),
        "phrase_med": round(float(np.median(phrases)) if phrases else 2.5, 2),
        "f0_range": round(rng, 1),
        "f0_move": round(float(np.median(moves)) if moves else 2.0, 1),
        "final_fall": round(falls / ends, 2) if ends else 0.6,
        "dynamics": round(float(np.std(loud)) if len(loud) > 2 else 5.0, 1),
        "silence_share": round(float(1 - speech_s / max(total_s, 1e-3)), 2),
        "speech_seconds": round(speech_s, 1),
    }


PLAUSIBLE = {"rate": (2.4, 6.8), "pause_med": (0.2, 1.3), "pause_long": (0.45, 2.6), "phrase_med": (0.8, 6.0),
             "pauses_per_min": (4, 40)}


def _syllables(word: str) -> int:
    w = word.lower()
    if re.search(r"[\u0900-\u097f]", w):                               # Devanagari: count aksharas
        cons = len(re.findall(r"[\u0915-\u0939\u0958-\u095f](?!\u094d)", w))
        vow = len(re.findall(r"[\u0904-\u0914]", w))
        return max(1, round((cons + vow) * 0.85))                         # inherent-vowel deletion
    w = re.sub(r"[^a-zà-ÿ']", "", w)
    if not w:
        return 0
    n = len(re.findall(r"[aeiouyà-ÿ]+", w))
    if w.endswith("e") and not w.endswith("le") and n > 1:
        n -= 1
    return max(1, n)


def asr_rate(x: np.ndarray, lang: str, speech_seconds: float) -> float | None:
    """Syllables per second from a transcript (robust to music, reverb and broadcast compression)."""
    try:
        from .engines.base import DecodeOptions
        from .live import asr_engine

        eng = asr_engine(lang or "en")
        n = len(x) / SR
        chunks = [(float(s), float(min(s + 20, n))) for s in np.arange(0, n, 20) if min(s + 20, n) - s > 1]
        t = eng.transcribe(x, chunks, DecodeOptions(language=lang or "en"))
        words = [w.text for seg in t.segments for w in (seg.words or [])] or \
            [w for seg in t.segments for w in seg.text.split()]
    except Exception:  # noqa: BLE001 — no transcriber for this language here
        return None
    syl = sum(_syllables(w) for w in words)
    if syl < 20 or speech_seconds <= 0:
        return None
    return syl / speech_seconds


def plausible(m: dict) -> tuple[dict, list[str]]:
    """Clamp measurements to the range of real speech; report what was out of range."""
    out, odd = dict(m), []
    for k, (lo, hi) in PLAUSIBLE.items():
        if k in out and not (lo <= out[k] <= hi):
            odd.append(k)
            out[k] = round(float(np.clip(out[k], lo, hi)), 2)
    if out["pause_long"] < out["pause_med"]:
        out["pause_long"] = round(out["pause_med"] * 1.8, 2)
    return out, odd


def load_speech(path: str | Path, isolate: bool = True, progress=None, max_seconds: float = 420) -> np.ndarray:
    """Decode a recording to 16 kHz mono; with isolate, remove music first (UVR)."""
    from .voicelab import decode

    mix = decode(path, 44100, 2)[: int(max_seconds * 44100)]
    if isolate:
        try:
            from .voicelab import separate

            voc, _bg = separate(mix, 44100, progress)
            mix = voc
        except Exception:  # noqa: BLE001 — no separation model: measure the mix
            pass
    mono = mix.mean(1) if mix.ndim > 1 else mix
    from scipy.signal import resample_poly

    return resample_poly(mono, 160, 441).astype(np.float32)


# ------------------------------------------------------------------ the style → an acting note
def describe(m: dict) -> str:
    """Numbers → a direction an expressive TTS model understands."""
    parts = []
    r = m["rate"]
    parts.append("Very slow and deliberate" if r < 3.3 else "Slow and measured" if r < 3.9 else
                 "Relaxed, unhurried pace" if r < 4.5 else "Natural conversational pace" if r < 5.3 else
                 "Quick, energetic pace")
    pl = m["pause_long"]
    parts.append("with long dramatic pauses between thoughts" if pl > 1.7 else
                 "with clear, natural pauses between sentences" if pl > 0.9 else "flowing with short pauses")
    fr = m["f0_range"]
    parts.append("wide, expressive melody — the voice rises and falls a lot" if fr > 9 else
                 "warm, varied intonation" if fr > 6 else "low, steady, controlled intonation")
    parts.append("phrases settle down at the end" if m["final_fall"] > 0.6 else
                 "phrases often lift or hang at the end, conversational" if m["final_fall"] < 0.4 else
                 "a mix of falling and held phrase endings")
    dy = m["dynamics"]
    parts.append("big shifts in intensity from soft to powerful" if dy > 6.5 else
                 "gentle, intimate dynamics" if dy < 3.5 else "natural changes in emphasis")
    return ", ".join(parts) + ". Sound like a real person speaking, never read-aloud or robotic."


def fish_tag(s: "Style") -> str:
    """A short inline direction for Fish S2 Pro, e.g. '[slow, deliberate, dramatic pauses]'."""
    w = ["slow, deliberate" if s.rate < 3.9 else "relaxed" if s.rate < 4.6 else "conversational"
         if s.rate < 5.3 else "brisk"]
    if s.pause_long > 1.7:
        w.append("dramatic pauses")
    w.append("expressive" if s.f0_range > 9 else "low and steady" if s.f0_range < 6 else "warm")
    if s.dynamics > 6.5:
        w.append("building intensity")
    return "[" + ", ".join(w) + "]"


# ------------------------------------------------------------------ built-in styles (numbers only)
BUILTIN_FILE = "delivery_styles.json"


def _assets() -> Path:
    from .platform_info import asset

    return asset("voices") / BUILTIN_FILE


def _user_file() -> Path:
    from .platform_info import user_data_dir

    p = user_data_dir() / "delivery"
    p.mkdir(parents=True, exist_ok=True)
    return p / "styles.json"


def builtin() -> list[Style]:
    try:
        return [Style(**{**d, "builtin": True}) for d in json.loads(_assets().read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def mine() -> list[Style]:
    try:
        return [Style(**d) for d in json.loads(_user_file().read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def all_styles() -> list[Style]:
    return builtin() + mine()


def get(sid: str) -> Style | None:
    return next((s for s in all_styles() if s.id == sid), None)


def save(s: Style):
    cur = [x for x in mine() if x.id != s.id] + [s]
    _user_file().write_text(json.dumps([x.to_dict() for x in cur], ensure_ascii=False, indent=1), encoding="utf-8")


def delete(sid: str):
    _user_file().write_text(json.dumps([x.to_dict() for x in mine() if x.id != sid], ensure_ascii=False, indent=1),
                            encoding="utf-8")


def learn(path: str | Path, name: str, language: str = "", progress=None) -> Style:
    """A recording you have the right to use → a delivery style (numbers only)."""
    if progress:
        progress(0.05, "Removing music…")
    x = load_speech(path, True, progress)
    if progress:
        progress(0.7, "Measuring pace, pauses and melody…")
    m = measure(x)
    if m["speech_seconds"] < 8:
        raise ValueError("Need at least ~10 seconds of clear speech to learn a delivery.")
    if progress:
        progress(0.8, "Counting syllables from a transcript…")
    r = asr_rate(x, language, m["speech_seconds"])
    if r:
        m["rate"] = round(r, 2)
    m, odd = plausible(m)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "style"
    s = Style(id=f"my-{slug}", name=name, description=describe(m)[:140], language=language,
              instruct=describe(m), source=Path(path).name + (f" (estimated: {', '.join(odd)})" if odd else ""),
              **{k: v for k, v in m.items() if k in Style.__dataclass_fields__})
    save(s)
    return s


# ------------------------------------------------------------------ applying a style
def sentence_pause(s: Style, emotion: str = "", seed: int = 0) -> float:
    rng = np.random.default_rng(seed)
    lo, hi = s.pause_med, max(s.pause_med * 1.1, s.pause_long * 0.8)
    p = lo + (hi - lo) * float(rng.beta(2, 3))
    if emotion in ("excited", "urgent", "angry"):
        p *= 0.8
    return float(np.clip(p, 0.18, 2.2))


def paragraph_pause(s: Style) -> float:
    return float(np.clip(s.pause_long * 1.25, 0.6, 2.8))


def rate_of(a: np.ndarray, sr: int) -> float | None:
    try:
        m = measure(a, sr)
    except Exception:  # noqa: BLE001
        return None
    return m["rate"] if m["speech_seconds"] >= 1.5 else None


def pace_correction(measured: float | None, s: Style, limit: float = 0.22) -> float:
    """Factor to multiply the duration by (>1 = slower) so the read lands on the style's rate."""
    if not measured or measured <= 0:
        return 1.0
    f = measured / s.rate
    return float(np.clip(f, 1 - limit, 1 + limit))


def time_stretch(a: np.ndarray, factor: float) -> np.ndarray:
    """Pitch-preserving stretch (factor 1.1 = 10 % longer)."""
    if abs(factor - 1.0) < 0.02 or len(a) < 4096:
        return a
    from .humanize import _stretch

    return _stretch(np.asarray(a, dtype=np.float32), int(len(a) * factor), win=2048)


@dataclass
class PaceTracker:
    """Learns how far an engine+voice is from the style's rate over the first few chunks, then holds it."""
    style: Style
    samples: list = field(default_factory=list)

    def factor(self, a: np.ndarray, sr: int) -> float:
        if len(self.samples) < 4:
            r = rate_of(a, sr)
            if r:
                self.samples.append(r)
        if not self.samples:
            return 1.0
        return pace_correction(float(np.median(self.samples)), self.style)
