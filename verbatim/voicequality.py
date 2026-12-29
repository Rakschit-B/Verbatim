# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voice quality (3.12): why cloned voices sounded bad, and the checks that fix it.

A cloned voice is only as good as its reference. Most bad clones come from:
* a reference that is too long, too short, too quiet, clipped, noisy, reverberant or has music under it,
* a wrong or missing reference transcript (Qwen3-TTS / Fish / VoxCPM use it to align the voice),
* one take of one sentence — so the voice has no range,
* engine misfires that nobody listens for: run-on hallucination after the line ends, skipped or repeated words,
  drifting into another voice.

This module
* cleans a reference (DC offset, silence trim, peak cap, quiet boost) and scores it 0–100 with plain advice,
* finds the cleanest 6–15 s of a long recording,
* joins several samples of one voice into one reference with their transcripts (more range),
* trims run-on output after the end of a line and detects it so the line can be retaken,
* reviews a generated take: a transcript comparison (word error rate) and a speaker-similarity score against
  the reference (CAM++ speaker embeddings, sherpa-onnx), and decides whether to retake.

Reference-cleaning, run-on detection and trimming follow the approach of Voicebox (MIT, © 2026 Voicebox
contributors — see THIRD_PARTY_NOTICES.md).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SPK_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
           "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx")
SPK_FILE = "campplus_en_voxceleb_16k.onnx"


# ------------------------------------------------------------------ helpers
def _frames_rms(a: np.ndarray, sr: int, ms: int = 20) -> np.ndarray:
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    n = max(1, int(sr * ms / 1000))
    k = len(a) // n
    if k == 0:
        return np.zeros(0)
    return np.sqrt(np.mean(a[:k * n].reshape(k, n) ** 2, 1) + 1e-12)


def _db(x):
    return 20 * np.log10(np.maximum(x, 1e-9))


# ------------------------------------------------------------------ cleaning a reference
def preprocess_reference(a: np.ndarray, sr: int, peak_target: float = 0.95, trim_top_db: float = 40.0,
                         edge_ms: int = 100) -> np.ndarray:
    """DC removal, edge-silence trim (40 dB under the peak keeps soft syllables), peak cap, quiet boost."""
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    if a.size == 0:
        return a
    a = a - float(a.mean())
    r = _frames_rms(a, sr, 20)
    if len(r):
        on = np.nonzero(_db(r) > _db(r.max()) - trim_top_db)[0]
        if len(on):
            n = int(sr * 0.02)
            s, e = on[0] * n, min(len(a), (on[-1] + 1) * n)
            pad = int(sr * edge_ms / 1000)
            head = min(pad, s)
            tail = min(pad, len(a) - e)
            a = a[s - head:e + tail]
    peak = float(np.abs(a).max()) if a.size else 0.0
    rms = float(np.sqrt(np.mean(a ** 2))) if a.size else 0.0
    if peak > peak_target and peak > 0:
        a = a * (peak_target / peak)
    elif 1e-4 < peak <= peak_target and 0 < rms < 0.05:
        g = min(0.08 / rms, peak_target / peak, 40.0)        # toward −22 dBFS RMS
        if g > 1:
            a = np.clip(a * g, -peak_target, peak_target)
    return a.astype(np.float32)


@dataclass
class Quality:
    score: int
    seconds: float
    issues: list = field(default_factory=list)      # plain-language problems
    tips: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return "Excellent" if self.score >= 85 else "Good" if self.score >= 70 else "Usable" if self.score >= 50 \
            else "Poor"


def quality(a: np.ndarray, sr: int, music: bool | None = None) -> Quality:
    """Score a reference clip 0–100: length, level, clipping, noise, reverb, music."""
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    sec = len(a) / sr if sr else 0
    issues, tips, score = [], [], 100.0
    st: dict = {"seconds": round(sec, 1)}
    if sec < 3:
        issues.append("Too short — under 3 seconds of speech.")
        tips.append("Record 8–15 seconds: a couple of full sentences in your normal speaking voice.")
        score -= 45
    elif sec < 6:
        score -= 15
        tips.append("6–15 seconds gives the engines more of the voice to learn from.")
    elif sec > 30:
        issues.append("Longer than 30 seconds — engines use only the first part.")
        tips.append("VERBATIM will pick the cleanest 6–15 seconds automatically.")
        score -= 5
    if not a.size:
        return Quality(0, 0, ["Empty recording."], [], st)
    peak = float(np.abs(a).max())
    clip = float(np.mean(np.abs(a) > 0.985))
    st["clipping_pct"] = round(clip * 100, 3)
    if clip > 0.001:
        issues.append(f"Clipping ({clip * 100:.2f}% of samples) — the recording was too loud.")
        tips.append("Record again a little further from the mic or with lower input gain.")
        score -= min(35, 8 + clip * 4000)
    r = _frames_rms(a, sr, 20)
    d = _db(r)
    loud = np.percentile(d, 95) if len(d) else -90
    floor = np.percentile(d, 10) if len(d) else -90
    snr = float(loud - floor)
    st["level_db"] = round(float(loud), 1)
    st["snr_db"] = round(snr, 1)
    if loud < -32:
        issues.append("Very quiet recording.")
        tips.append("Speak closer to the microphone.")
        score -= 15
    if snr < 20:
        issues.append(f"Background noise is close to the voice (about {snr:.0f} dB apart).")
        tips.append("Record in a quiet room; turn off fans and AC; avoid open windows.")
        score -= min(40, 15 + (20 - snr) * 2.0)
    elif snr < 30:
        score -= (30 - snr) * 0.8
    # reverb: how slowly energy decays after speech offsets
    tail = []
    on = d > loud - 25
    for i in range(1, len(on) - 12):
        if on[i - 1] and not on[i:i + 12].any():               # a real offset: 240 ms of quiet follows
            tail.append(float(d[i - 1] - d[i + 4]))            # dB dropped in the first 100 ms
    if tail:
        decay = float(np.median(tail))                         # dB dropped in 100 ms (dry rooms: 25+ dB)
        st["decay_db"] = round(decay, 1)
        if decay < 10:
            issues.append("Possible echo / room reverb in the recording.")
            tips.append("Record in a small furnished room (curtains, sofa) or a wardrobe — not a bare room.")
            score -= min(15, (10 - decay) * 2.0)
    if music is None:
        try:
            from .voicelab import music_likely

            music = bool(music_likely(a, sr))
        except Exception:  # noqa: BLE001
            music = False
    if music:
        issues.append("Music or another sound is playing under the voice.")
        tips.append("Use a clean recording, or tick “Remove music first”.")
        score -= 25
    _ = peak
    return Quality(int(max(0, min(100, round(score)))), round(sec, 1), issues, tips, st)


def best_window(a: np.ndarray, sr: int, lo: float = 6.0, hi: float = 15.0) -> tuple[int, int]:
    """The cleanest stretch of 6–15 s: steady level, few long gaps, no clipping, cut at quiet points."""
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    n = len(a)
    if n <= hi * sr:
        return 0, n
    r = _frames_rms(a, sr, 100)                                  # 100 ms frames
    d = _db(r)
    thr = np.percentile(d, 90) - 25
    speech = d > thr
    clip = np.array([np.mean(np.abs(a[i * sr // 10:(i + 1) * sr // 10]) > 0.985) for i in range(len(r))])
    best, best_s = (0, int(hi * sr)), -1e9
    w = int(hi * 10)
    for s in range(0, max(1, len(r) - int(lo * 10)), 5):
        e = min(len(r), s + w)
        sp = speech[s:e]
        if sp.mean() < 0.55:
            continue
        gaps = np.diff(np.concatenate([[0], (~sp).astype(int), [0]]))
        longest = 0
        starts, ends = np.nonzero(gaps == 1)[0], np.nonzero(gaps == -1)[0]
        if len(starts):
            longest = int((ends - starts).max())
        sc = sp.mean() * 2 - np.std(d[s:e][sp]) / 20 - clip[s:e].mean() * 50 - max(0, longest - 8) * 0.1
        if sc > best_s:
            best_s, best = sc, (s, e)
    s, e = best
    while s < e - 1 and not speech[s]:                         # no silence/noise padding at the edges
        s += 1
    while e - 1 > s and not speech[e - 1]:
        e -= 1
    s, e = max(0, s - 2), min(len(r), e + 2)
    # snap edges to the quietest 100 ms nearby
    def snap(i):
        lo_i, hi_i = max(0, i - 5), min(len(r), i + 5)
        return lo_i + int(np.argmin(r[lo_i:hi_i])) if hi_i > lo_i else i
    s, e = snap(s), snap(e)
    if e - s < lo * 10:                                          # snapping must not make it too short
        e = min(len(r), s + int(lo * 10))
        s = max(0, e - int(lo * 10))
    return int(s * sr / 10), int(min(n, e * sr / 10))


def combine(samples: list[tuple[np.ndarray, str]], sr: int, max_seconds: float = 28.0,
            gap: float = 0.3) -> tuple[np.ndarray, str]:
    """Several clean samples of one voice → one reference + its transcript (more range for the engine)."""
    parts, texts, total = [], [], 0.0
    sil = np.zeros(int(gap * sr), dtype=np.float32)
    for a, t in samples:
        a = np.asarray(a, dtype=np.float32)
        if total + len(a) / sr > max_seconds and parts:
            break
        parts += [a, sil]
        texts.append(t.strip())
        total += len(a) / sr + gap
    if not parts:
        return np.zeros(0, np.float32), ""
    return np.concatenate(parts[:-1]), " ".join(x for x in texts if x)


# ------------------------------------------------------------------ run-on output (missed end-of-speech)
def has_runaway(a: np.ndarray, sr: int, silence_db: float = -40.0, max_gap_ms: int = 2000) -> bool:
    """Speech, a long silence, then more sound: the model missed the end and kept going."""
    r = _frames_rms(np.asarray(a, dtype=np.float32), sr, 20)
    sp = _db(r) >= silence_db
    seen, run = False, 0
    for s in sp:
        if s:
            if seen and run >= max_gap_ms // 20:
                return True
            seen, run = True, 0
        elif seen:
            run += 1
    return False


def trim_output(a: np.ndarray, sr: int, silence_db: float = -40.0, keep_ms: int = 200, max_gap_ms: int = 1000,
                min_continuation_ms: int = 1500, fade_ms: int = 30) -> np.ndarray:
    """Cut a take at a long internal gap when little speech follows it (hallucinated tail), trim the end."""
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    n = int(sr * 0.02)
    r = _frames_rms(a, sr, 20)
    if not len(r):
        return a
    sp = _db(r) >= silence_db
    on = np.nonzero(sp)[0]
    if not len(on):
        return a
    first = max(0, on[0] - 1)
    suffix = np.cumsum(sp[::-1])[::-1]
    cut = len(sp)
    i = first
    while i < len(sp):
        if sp[i]:
            i += 1
            continue
        g0 = i
        while i < len(sp) and not sp[i]:
            i += 1
        if i - g0 >= max_gap_ms // 20:
            after = suffix[i] if i < len(sp) else 0
            if after * 20 < min_continuation_ms:
                cut = g0
                break
    end = cut
    while end > first and not sp[end - 1]:
        end -= 1
    end = min(end + keep_ms // 20, cut)
    out = a[first * n:min(len(a), end * n)].copy()
    f = int(sr * fade_ms / 1000)
    if 0 < f < len(out):
        out[-f:] *= np.cos(np.linspace(0, np.pi / 2, f)) ** 2
    return out


# ------------------------------------------------------------------ review: words and voice
def _norm_words(t: str) -> list[str]:
    t = re.sub(r"\[[^\]]*\]", " ", t.lower())                 # performance tags are not words
    return re.findall(r"[\w']+", t)


def word_error_rate(ref: str, hyp: str) -> float:
    r, h = _norm_words(ref), _norm_words(hyp)
    if not r:
        return 0.0
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / len(r)


_SPK = {}


def speaker_model(progress=None) -> Path:
    from .download import fetch
    from .platform_info import models_dir, resource_root

    b = resource_root() / "models" / "speaker" / SPK_FILE
    if b.exists():
        return b
    p = models_dir() / "speaker" / SPK_FILE
    if not p.exists():
        fetch(SPK_URL, p, progress, "voice-similarity model")
    return p


def embedding(a: np.ndarray, sr: int) -> np.ndarray:
    """Speaker embedding (CAM++, 192-d, 16 kHz) — used only to compare a take with its own reference."""
    import sherpa_onnx

    if "x" not in _SPK:
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(speaker_model()), num_threads=2)
        _SPK["x"] = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
    ex = _SPK["x"]
    a = np.asarray(a, dtype=np.float32)
    if a.ndim > 1:
        a = a.mean(1)
    if sr != 16000:
        from scipy.signal import resample_poly

        g = np.gcd(sr, 16000)
        a = resample_poly(a, 16000 // g, sr // g).astype(np.float32)
    s = ex.create_stream()
    s.accept_waveform(16000, a)
    s.input_finished()
    v = np.asarray(ex.compute(s), dtype=np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def similarity(a: np.ndarray, sr_a: int, b: np.ndarray, sr_b: int) -> float:
    return float(np.dot(embedding(a, sr_a), embedding(b, sr_b)))


@dataclass
class Review:
    score: int
    wer: float | None = None
    similarity: float | None = None
    runaway: bool = False
    clipped: bool = False
    retake: bool = False
    notes: list = field(default_factory=list)


def review(take: np.ndarray, sr: int, text: str, lang: str = "en", ref: tuple | None = None,
           transcriber=None, sim_floor: float = 0.45) -> Review:
    """Score a generated take: words (needs a transcriber for the language), voice (needs a reference),
    run-on, clipping. retake=True when something fixable went wrong."""
    rv = Review(100)
    take = np.asarray(take, dtype=np.float32)
    if take.ndim > 1:
        take = take.mean(1)
    if has_runaway(take, sr):
        rv.runaway, rv.retake = True, True
        rv.score -= 30
        rv.notes.append("Ran on after the line ended")
    if float(np.mean(np.abs(take) > 0.985)) > 0.002:
        rv.clipped = True
        rv.score -= 15
        rv.notes.append("Clipped")
    if transcriber is not None and len(_norm_words(text)) >= 3:
        try:
            hyp = transcriber(take, sr, lang)
            rv.wer = round(word_error_rate(text, hyp), 3)
            rv.score -= int(min(60, rv.wer * 100))
            if rv.wer > 0.25:
                rv.retake = True
                rv.notes.append(f"Words differ from the script ({rv.wer:.0%})")
        except Exception:  # noqa: BLE001
            pass
    if ref is not None and len(take) > sr * 1.5:
        try:
            rv.similarity = round(similarity(take, sr, ref[0], ref[1]), 3)
            if rv.similarity < sim_floor:
                rv.score -= 35
                rv.retake = True
                rv.notes.append(f"Drifted from the voice (similarity {rv.similarity:.2f})")
        except Exception:  # noqa: BLE001
            pass
    rv.score = max(0, rv.score)
    return rv


def default_transcriber():
    """VERBATIM's own fast recogniser for the review (Parakeet: English + 24 European languages)."""
    def run(a, sr, lang):
        from scipy.signal import resample_poly

        from .engines.base import DecodeOptions
        from .live import asr_engine

        x = np.asarray(a, dtype=np.float32)
        if sr != 16000:
            g = np.gcd(sr, 16000)
            x = resample_poly(x, 16000 // g, sr // g).astype(np.float32)
        eng = asr_engine(lang or "en")
        t = eng.transcribe(x, [(0.0, len(x) / 16000)], DecodeOptions(language=lang or "en"))
        return " ".join(s.text for s in t.segments)
    return run


# ------------------------------------------------------------------ long text → chunks with quiet-point joins
def crossfade_join(parts: list[np.ndarray], sr: int, fade_ms: int = 40, gap_ms: int = 0) -> np.ndarray:
    out = np.zeros(0, np.float32)
    f = int(sr * fade_ms / 1000)
    for p in parts:
        p = np.asarray(p, dtype=np.float32)
        if gap_ms:
            out = np.concatenate([out, np.zeros(int(sr * gap_ms / 1000), np.float32)])
        if len(out) > f and len(p) > f and not gap_ms:
            ramp = np.linspace(0, 1, f, dtype=np.float32)
            out[-f:] = out[-f:] * (1 - ramp) + p[:f] * ramp
            out = np.concatenate([out, p[f:]])
        else:
            out = np.concatenate([out, p])
    return out



# ------------------------------------------------------------------ 3.12: how alike are our voices
def voice_similarities(voices: list[tuple[str, "np.ndarray", int]]) -> list[tuple[str, str, float]]:
    """Every pair of voices with their speaker-embedding similarity, most alike first. Two characters above
    ~0.75 will be hard to tell apart in a dialogue. (The idea of mapping voices by their embeddings comes from
    Real-Time-Voice-Cloning's toolbox.)"""
    embs = [(n, embedding(a, sr)) for n, a, sr in voices if len(a) > sr]
    out = []
    for i in range(len(embs)):
        for j in range(i + 1, len(embs)):
            out.append((embs[i][0], embs[j][0], float(np.dot(embs[i][1], embs[j][1]))))
    return sorted(out, key=lambda x: -x[2])
