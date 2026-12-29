# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voice Studio jobs: transcript → translation → timed voiceover → exports.

A job lives next to the transcript, in "<output folder>/Voice Studio/", as
"<file> — <Language>.voice.json", so translations can be reopened, edited and re-voiced.

Timing fit: each translated line is spoken in the slot of the original line (until the next line
starts). If the voice is longer than the slot it is re-spoken faster (up to ×1.30); if it still
overruns, the line is flagged "too long — shorten the translation" and starts no earlier than the
previous line ends, so voices never overlap.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .model import Transcript
from .platform_info import IS_WINDOWS, ffmpeg_path
from .translate import LANG_NAMES

SR = 48000           # voiceover sample rate (tts.SAMPLE_RATE)
MAX_SPEEDUP = 1.30
SPLIT_LONGER_THAN = 9.0     # seconds: long transcript segments are split at sentence ends for dubbing


@dataclass
class Line:
    i: int
    start: float
    end: float
    speaker: str
    source: str
    text: str = ""
    edited: bool = False
    fit: str = ""            # "", "ok", "faster ×1.15", "too long +1.2 s", "shifted +0.4 s"
    speed: float = 1.0
    spoken: float = 0.0      # seconds of generated speech
    voice: str = ""          # per-line voice override ("" = the speaker's voice)
    pace: float = 1.0        # per-line pace adjustment (×)
    check: str = ""          # back-translation into the source language (meaning check)
    emotion: str = ""        # performance direction (direction.py): neutral, warm, inspiring, …
    intensity: float = 0.5   # 0.3 subtle · 0.5 natural · 0.8 strong
    emphasis: str = ""       # words to stress, comma-separated
    take: int = 0            # re-take counter: a new take = a new performance of the same line


@dataclass
class VoiceJob:
    source_json: str
    media: str
    src_lang: str
    tgt_lang: str
    engine: str = "offline"
    model: str = ""
    lines: list[Line] = field(default_factory=list)
    voices: dict = field(default_factory=dict)     # speaker -> kokoro speaker id
    speed: float = 1.0
    quality: str = "standard"                      # "standard" | "studio"
    style: str = "natural"                         # translation style: faithful | natural | creative
    clone_engine: str = "auto"                     # custom voices: auto | chatterbox | zipvoice | elevenlabs
    eleven_model: str = "eleven_v3"
    music: dict = field(default_factory=dict)      # music bed settings (music.py): file, mode, level…
    keep_background: bool = False                  # dubbing: keep original music & effects, remove original voice
    fx_preset: str = ""                            # voice finishing preset (fx.PRESETS)
    sequential: bool = False                       # script voiceover: lines follow each other (no video timing)
    paragraph_ends: list = field(default_factory=list)   # script jobs: line indexes that end a paragraph
    natural: float = 0.7                           # 3.10 natural delivery: phrase pauses + intonation (0 = off)
    breaths: bool = True                           # 3.10 soft breaths before longer pauses
    style: str = ""                                # 3.11 delivery style id (prosody.py): pace, pauses, melody
    flow: bool = True                              # 3.11 HD voices read whole passages, not sentence by sentence
    scene: bool = False                            # 3.12 dialogue scenes in one performance (Fish Audio Drama 3)
    duration: float = 0.0
    created: str = ""
    updated: str = ""
    translated: str = ""
    rendered: str = ""
    outputs: dict = field(default_factory=dict)

    # ---------------------------------------------------------------- persistence
    @property
    def path(self) -> Path:
        src = Path(self.source_json)
        return src.parent / "Voice Studio" / f"{self.stem} — {LANG_NAMES.get(self.tgt_lang, self.tgt_lang)}.voice.json"

    @property
    def stem(self) -> str:
        s = Path(self.source_json).stem
        return s[:-7] if s.endswith(".script") else s

    def save(self) -> Path:
        self.updated = datetime.now().isoformat(timespec="seconds")
        p = self.path
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
        return p

    @staticmethod
    def load(path: str | Path) -> "VoiceJob":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        names = set(Line.__dataclass_fields__)
        d["lines"] = [Line(**{k: v for k, v in x.items() if k in names}) for x in d.get("lines", [])]
        jn = set(VoiceJob.__dataclass_fields__)
        return VoiceJob(**{k: v for k, v in d.items() if k in jn})

    def speakers(self) -> list[str]:
        out = []
        for ln in self.lines:
            if ln.speaker not in out:
                out.append(ln.speaker)
        return out


# ====================================================================== create
def new_job(source_json: str | Path, tgt_lang: str) -> VoiceJob:
    payload = json.loads(Path(source_json).read_text(encoding="utf-8"))
    t = Transcript.from_dict(payload["transcript"])
    job = VoiceJob(str(source_json), payload.get("source_path", ""), t.language if t.language not in ("unknown", "auto") else "en",
                   tgt_lang, duration=float(payload.get("info", {}).get("duration", 0) or 0),
                   created=datetime.now().isoformat(timespec="seconds"), natural=0.35, breaths=False)
    existing = job.path
    if existing.exists():  # reopen previous work on the same language
        return VoiceJob.load(existing)
    for seg in t.segments:
        for s, e, txt in _sentences(seg):
            job.lines.append(Line(len(job.lines), round(s, 3), round(e, 3), seg.speaker or "Speaker", txt))
    return job


def new_script_job(script: str, lang: str, title: str, folder: str | Path, tgt_lang: str = "") -> VoiceJob:
    """A voiceover from a written script (no video): one line per sentence, spoken back to back with
    natural pauses. tgt_lang ≠ lang translates the script first (Translate button)."""
    folder = Path(folder)
    safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip() or "Voiceover"
    src = folder / f"{safe}.script.json"
    folder.mkdir(parents=True, exist_ok=True)
    src.write_text(json.dumps({"title": title, "language": lang, "script": script}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tgt = tgt_lang or lang
    job = VoiceJob(str(src), "", lang, tgt, sequential=True, created=datetime.now().isoformat(timespec="seconds"))
    if job.path.exists():
        old = VoiceJob.load(job.path)
        if [ln.source for ln in old.lines] == [x for x in split_script(script)[0]]:
            return old
    sentences, para_ends = split_script(script)
    t = 0.0
    for k, sent in enumerate(sentences):
        dur = max(1.0, len(sent) / CHARS_PER_SEC.get(lang, 15.0))
        job.lines.append(Line(k, round(t, 3), round(t + dur, 3), "Narrator", sent, text=sent if tgt == lang else ""))
        t += dur + 0.4
    job.paragraph_ends = para_ends
    job.duration = t
    return job


def split_script(script: str) -> tuple[list[str], list[int]]:
    out, ends = [], []
    for para in re.split(r"\n\s*\n", script.strip()):
        para = " ".join(para.split())
        if not para:
            continue
        parts = [p.strip() for p in re.split(r"(?<=[.!?।。？！])\s+", para) if p.strip()]
        out.extend(parts)
        ends.append(len(out) - 1)
    return out, ends


def _sentences(seg):
    """Split long segments at sentence ends using word timings."""
    text = seg.text.strip()
    if seg.end - seg.start <= SPLIT_LONGER_THAN or not seg.words:
        return [(seg.start, seg.end, text)] if text else []
    out, cur = [], []
    for w in seg.words:
        cur.append(w)
        dur = cur[-1].end - cur[0].start
        if (re.search(r"[.!?।]$", w.text.strip()) and dur >= 2.0) or dur >= 14.0:
            out.append(cur)
            cur = []
    if cur:
        if out and cur[-1].end - cur[0].start < 1.5:
            out[-1].extend(cur)
        else:
            out.append(cur)
    res = []
    for ws in out:
        txt = " ".join(x.text.strip() for x in ws).strip()
        if txt:
            res.append((ws[0].start, ws[-1].end, txt))
    return res


# ====================================================================== translate
def translate_job(job: VoiceJob, translator, vocabulary: str = "", progress=None, only_empty: bool = False,
                  polish: bool = True) -> VoiceJob:
    idx = [k for k, ln in enumerate(job.lines) if not (only_empty and ln.text.strip()) and not ln.edited]
    if not idx:
        return job
    src = [job.lines[k].source for k in idx]
    spk = [job.lines[k].speaker for k in idx]
    ctx = Path(job.media).stem if job.media else ""
    out = translator.translate(src, job.src_lang, job.tgt_lang, vocabulary=vocabulary, context=ctx, speakers=spk,
                               progress=progress, style=job.style, polish=polish)
    for k, txt in zip(idx, out):
        job.lines[k].text = txt
        job.lines[k].fit = ""
        job.lines[k].check = ""
    job.engine = translator.name
    job.model = getattr(translator, "model", "") or ""
    job.translated = datetime.now().isoformat(timespec="seconds")
    job.save()
    return job


def check_meaning(job: VoiceJob, translator, progress=None) -> VoiceJob:
    """Back-translate every line into the source language so a reviewer can verify the meaning."""
    idx = [k for k, ln in enumerate(job.lines) if ln.text.strip()]
    back = translator.back_translate([job.lines[k].text for k in idx], job.src_lang, job.tgt_lang, progress=progress)
    for k, txt in zip(idx, back):
        job.lines[k].check = txt
    job.save()
    return job


def direct_job(job: VoiceJob, translator=None, only_empty: bool = False) -> int:
    """Mark how each line should be performed. translator = ClaudeTranslator → Claude directs the whole
    script; None → built-in rules. Returns lines directed."""
    from . import direction

    idx = [k for k, ln in enumerate(job.lines) if ln.text.strip() and not (only_empty and ln.emotion)]
    if not idx:
        return 0
    texts = [job.lines[k].text for k in idx]
    got = direction.claude_direct(texts, job.tgt_lang, translator) if translator else direction.auto_direct(texts)
    for k, g in zip(idx, got):
        ln = job.lines[k]
        ln.emotion, ln.intensity, ln.emphasis = g["emotion"], g["intensity"], g["emphasis"]
    job.save()
    return len(idx)


CHARS_PER_SEC = {"hi": 13.0, "ja": 7.5, "zh": 5.5, "ko": 8.0}


def shorten_long_lines(job: VoiceJob, translator, vocabulary: str = "") -> int:
    """Ask the translator (Claude) to rewrite lines flagged 'too long' to fit their slot. Returns lines changed."""
    items = []
    for ln in job.lines:
        if ln.fit.startswith("too long") and ln.text.strip() and ln.spoken > 0:
            nxt = next((x.start for x in job.lines[ln.i + 1:] if x.text.strip()), ln.end + 1.0)
            slot = max(ln.end, nxt - 0.08) - ln.start
            ratio = max(0.5, min(0.95, slot * 1.25 / ln.spoken))   # what fits after the allowed speed-up
            items.append((ln.i + 1, ln.source, ln.text, max(8, int(len(ln.text) * ratio))))
    got = translator.shorten(items, job.src_lang, job.tgt_lang, vocabulary) if items else {}
    for n, txt in got.items():
        ln = job.lines[n - 1]
        if txt and txt != ln.text:
            ln.text, ln.edited, ln.fit, ln.check = txt, True, "", ""
    job.save()
    return len(got)


# ====================================================================== voice
def _trim(a: np.ndarray, thr: float = 0.01) -> np.ndarray:
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return a[:0]
    s = max(0, idx[0] - int(0.03 * SR))
    e = min(len(a), idx[-1] + int(0.06 * SR))
    return a[s:e]



FLOW_CHARS = 280          # an HD engine reads up to this much in one breath of context


def _pace(a: np.ndarray, pacer) -> np.ndarray:
    """Stretch an HD read toward the delivery style's speaking rate (pitch unchanged)."""
    from .prosody import time_stretch

    return time_stretch(a, pacer.factor(a, SR)).astype(np.float32)


def _flow_groups(job: "VoiceJob", sid_of) -> list[list[int]]:
    """Consecutive script lines that an HD voice should read as one passage (same voice and emotion, same
    paragraph). A model that sees the whole passage phrases it like a person; sentence-by-sentence reads
    are what make AI voiceovers sound like a list."""
    groups: list[list[int]] = []
    cur: list[int] = []
    chars = 0
    for k, ln in enumerate(job.lines):
        sid = sid_of(ln) if ln.text.strip() else ""
        ok = job.sequential and job.flow and str(sid).startswith("hd:") and not ln.take
        if cur and ok and getattr(job, "scene", False):   # 3.12: several characters in one performance
            prev = job.lines[cur[-1]]
            voices = {sid_of(job.lines[g]) for g in cur} | {sid}
            fits = (len(voices) <= 3 and all(str(v).startswith(("hd:my:", "hd:d:")) for v in voices)
                    and len((" ".join(job.lines[g].text for g in cur)
                                                                     + ln.text).encode()) <= 900 and len(cur) < 8)
            if fits:
                cur.append(k)
                chars += len(ln.text) + 1
                continue
        if cur and ok:
            prev = job.lines[cur[-1]]
            strong = {"whisper", "excited", "angry", "sad", "urgent"}
            emo_ok = (prev.emotion or "") == (ln.emotion or "") or not ({prev.emotion, ln.emotion} & strong)
            same = (sid_of(prev) == sid and emo_ok
                    and (cur[-1] not in job.paragraph_ends) and chars + len(ln.text) <= FLOW_CHARS
                    and len(cur) < 5 and abs((prev.pace or 1) - (ln.pace or 1)) < 1e-3)
            if same:
                cur.append(k)
                chars += len(ln.text) + 1
                continue
        if cur:
            groups.append(cur)
        cur, chars = ([k], len(ln.text)) if ok else ([], 0)
        if not ok:
            groups.append([k])
    if cur:
        groups.append(cur)
    return groups


def _split_points(a: np.ndarray, texts: list[str]) -> list[int]:
    """Where each sentence of a passage ends inside its audio: at the quietest 10 ms near the point the
    character count predicts."""
    total = sum(len(t) for t in texts) or 1
    hop = int(0.01 * SR)
    n = len(a) // hop
    if n < 3:
        return [len(a)] * len(texts)
    env = np.sqrt(np.mean(a[:n * hop].reshape(n, hop) ** 2, 1) + 1e-12)
    env = np.convolve(env, np.ones(5) / 5, mode="same")
    pts, acc, last = [], 0, 0
    for t in texts[:-1]:
        acc += len(t)
        guess = int(n * acc / total)
        lo, hi = max(last + 20, guess - 60), min(n - 20, guess + 60)
        if hi <= lo:
            pts.append(max(last + 1, min(n - 1, guess)) * hop)
        else:
            j = lo + int(np.argmin(env[lo:hi]))
            pts.append(j * hop)
            last = j
    return pts + [len(a)]


def render(job: VoiceJob, synth, progress=None, mix: bool = True, video: bool = True) -> dict:
    """Speak every line in its slot, then write voice track, mix, video and subtitles."""
    from .tts import default_voices

    spk = job.speakers()
    defaults = dict(zip(spk, default_voices(job.tgt_lang, len(spk))))
    dur = max(job.duration, max((ln.end for ln in job.lines), default=0) + 2.0)
    track = np.zeros(int(dur * SR) + SR * 10, dtype=np.float32)
    prev_end = 0.0
    n = len(job.lines)

    def sid_of(ln):
        return ln.voice or job.voices.get(ln.speaker) or defaults.get(ln.speaker, "")

    style = None
    if getattr(job, "style", ""):
        from . import prosody

        style = prosody.get(job.style)
    pacer = None
    if style is not None:
        from .prosody import PaceTracker

        pacer = PaceTracker(style)
    groups = _flow_groups(job, sid_of) if job.sequential else [[k] for k in range(n)]
    head_of = {g[0]: g for g in groups}
    skip: set[int] = set()
    for k, ln in enumerate(job.lines):
        if k in skip:
            continue
        if progress:
            progress(k / max(1, n), f"Voicing line {k + 1} of {n}")
        if not ln.text.strip():
            ln.fit, ln.spoken = "no translation", 0.0
            continue
        sid = sid_of(ln)
        group = head_of.get(k, [k])
        if job.sequential:   # script voiceover: follow on with a natural pause
            from .music import BedSettings

            if prev_end == 0.0:
                start = BedSettings.from_dict(job.music).intro_s if job.music.get("file") else 0.3
            else:
                para = (k - 1) in job.paragraph_ends
                if style is not None:
                    from .prosody import paragraph_pause, sentence_pause

                    pause = paragraph_pause(style) if para else sentence_pause(style, ln.emotion or "", seed=k)
                    if para and job.music.get("file"):
                        pause += 0.5
                else:
                    pause = 0.45 + ((0.95 if job.music.get("file") else 0.35) if para else 0.0)  # music breathes
                    if ln.emotion in ("calm", "inspiring", "sad", "whisper"):
                        pause += 0.2
                start = prev_end + pause
            slot = 1e9
        else:
            nxt = next((x.start for x in job.lines[k + 1:] if x.text.strip()), dur)
            start = max(ln.start, prev_end + 0.05)       # never overlap the previous voice
            slot = max(ln.end, nxt - 0.08) - start
        from .direction import info as _emo

        dirn = {"emotion": ln.emotion or "neutral", "intensity": ln.intensity, "emphasis": ln.emphasis}
        if style is not None:
            from .prosody import fish_tag

            dirn.update(instruct=style.instruct, style_tag=fish_tag(style), pause_scale=style.pause_med / 0.42)
        base = job.speed * (ln.pace or 1.0) * (_emo(ln.emotion)["pace"] if ln.emotion else 1.0)
        speed = base
        if len(group) > 1:                       # 3.11 flow: one passage, one performance
            texts = [job.lines[g].text.strip() for g in group]
            gsids = [sid_of(job.lines[g]) for g in group]
            if len(set(gsids)) > 1:                       # 3.12: a scene — every character in one take
                a = _trim(_scene_cached(job, list(zip(gsids, texts))))
            else:
                passage = Line(ln.i, ln.start, ln.end, ln.speaker, " ".join(job.lines[g].source for g in group),
                               text=" ".join(texts), emotion=ln.emotion, intensity=ln.intensity,
                               emphasis=ln.emphasis, pace=ln.pace)
                a = _trim(_speak_cached(job, synth, passage, sid, speed, dirn))
            if pacer is not None:
                a = _pace(a, pacer)
            cuts = _split_points(a, texts)
            t0 = 0
            for g, cut in zip(group, cuts):
                sub = job.lines[g]
                sub.start, sub.end = round(start + t0 / SR, 3), round(start + cut / SR, 3)
                sub.speed, sub.spoken, sub.fit = round(speed, 2), round((cut - t0) / SR, 2), "ok · read as one passage"
                t0 = cut
            skip.update(group[1:])
            need = len(a) / SR
            i0 = int(start * SR)
            if i0 + len(a) > len(track):
                track = np.concatenate([track, np.zeros(i0 + len(a) - len(track) + SR, dtype=np.float32)])
            track[i0:i0 + len(a)] += a
            prev_end = start + need
            continue
        if pacer is not None and not str(sid).startswith("hd:") and pacer.samples:
            speed = base / pacer.factor(np.zeros(0, np.float32), SR)   # stock engines: steer by speed
        a = _trim(_speak_cached(job, synth, ln, sid, speed, dirn))
        if pacer is not None:
            if str(sid).startswith("hd:"):
                a = _pace(a, pacer)
            else:
                pacer.factor(a, SR)
        need = len(a) / SR
        for _ in range(3):  # speed up until it fits (speech rate is not exactly proportional to the setting)
            if need <= slot or slot <= 0.3 or speed >= base * MAX_SPEEDUP - 1e-3:
                break
            speed = min(base * MAX_SPEEDUP, speed * need / slot * 1.04)
            a = _trim(_speak_cached(job, synth, ln, sid, speed, dirn))
            need = len(a) / SR
        if job.sequential:
            ln.start, ln.end = round(start, 3), round(start + need, 3)
        shift = 0.0 if job.sequential else start - ln.start
        over = need - slot
        ln.speed, ln.spoken = round(speed, 2), round(need, 2)
        if over > 0.25:
            ln.fit = f"too long +{over:.1f} s"
        elif shift > 0.25:
            ln.fit = f"shifted +{shift:.1f} s"
        elif speed > base * 1.03:
            ln.fit = f"faster ×{speed / base:.2f}"
        else:
            ln.fit = "ok"
        i0 = int(start * SR)
        if i0 + len(a) > len(track):
            track = np.concatenate([track, np.zeros(i0 + len(a) - len(track) + SR, dtype=np.float32)])
        track[i0:i0 + len(a)] += a
        prev_end = start + need
    if job.fx_preset:
        from .fx import PRESETS, apply

        n0 = len(track)
        track = apply(track, PRESETS.get(job.fx_preset, []), SR)[:max(n0, len(track))]
    end = int(prev_end * SR) + int(0.5 * SR) if job.sequential else max(int(dur * SR), int(prev_end * SR) + int(0.5 * SR))
    if job.sequential:
        job.duration = prev_end + 0.5
    track = track[:end]
    peak = float(np.abs(track).max()) if len(track) else 0
    if peak > 0:
        track *= min(1.0, 0.89 / peak)
    outs = _write_outputs(job, track, mix, video, progress)
    job.outputs = outs
    job.rendered = datetime.now().isoformat(timespec="seconds")
    job.save()
    _log(job)
    if progress:
        progress(1.0, "Voiceover ready")
    return outs


def _scene_cached(job: VoiceJob, lines: list[tuple[str, str]]) -> np.ndarray:
    """A multi-character passage through the Fish Audio server (Drama 3), cached like any take."""
    import hashlib

    from . import hdvoice

    key = json.dumps(["scene", lines, job.tgt_lang], ensure_ascii=False)
    f = job.path.parent / ".takes" / job.stem / f"scene-{hashlib.sha1(key.encode()).hexdigest()[:16]}.npy"
    if f.exists():
        try:
            return np.load(f)
        except (OSError, ValueError):
            pass
    a, sr = hdvoice.speak_scene(lines, job.tgt_lang)
    if sr != SR:
        from scipy.signal import resample_poly

        g = np.gcd(sr, SR)
        a = resample_poly(a, SR // g, sr // g).astype(np.float32)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        np.save(f, np.asarray(a, dtype=np.float32))
    except OSError:
        pass
    return a


def _speak_cached(job: VoiceJob, synth, ln: Line, sid, speed: float, dirn: dict) -> np.ndarray:
    """Every spoken line is cached by everything that shapes it, so re-generating only re-voices what changed —
    and a re-take (ln.take + 1) gives a fresh performance of one line."""
    import hashlib

    nat = float(getattr(job, "natural", 0.0) or 0.0)
    if job.clone_engine == "elevenlabs" and str(sid).startswith("my:"):
        nat = 0.0                                  # ElevenLabs v3 already performs pauses and intonation
    if str(sid).startswith("hd:"):
        nat = 0.0                                  # 3.11: HD models phrase whole passages better than we can
    key = json.dumps([ln.text, job.tgt_lang, str(sid), round(float(speed), 3), dirn, job.quality, job.clone_engine,
                      job.eleven_model, ln.take] + ([round(nat, 2), bool(job.breaths)] if nat else [])
                     + ([dirn.get("instruct", ""), dirn.get("style_tag", "")] if dirn.get("instruct") else []),
                     ensure_ascii=False, sort_keys=True)
    h = hashlib.sha1(key.encode()).hexdigest()[:16]
    cache = job.path.parent / ".takes" / job.stem
    f = cache / f"{h}.npy"
    if f.exists():
        try:
            return np.load(f)
        except (OSError, ValueError):
            pass
    old = getattr(synth, "seed", None)
    if ln.take and old is not None:
        synth.seed = int(old) + 1000 * ln.take
    try:
        from . import texttags

        if texttags.has_tags(ln.text):              # 3.12 inline [pause 500ms], [slow]…[/slow], [spell], [[w|say]]
            keep = str(sid).startswith("hd:")
            a = texttags.render(ln.text, lambda t, m: synth.speak(t, job.tgt_lang, sid, speed * m, dirn), SR,
                                keep_perform=keep)
        elif nat > 0:
            from .humanize import assemble

            a = assemble(lambda t, sp: synth.speak(t, job.tgt_lang, sid, sp, dirn), ln.text, speed,
                         dirn.get("emotion", ""), nat, bool(job.breaths), trim=_trim,
                         pause_scale=float(dirn.get("pause_scale", 1.0)))
        else:
            a = synth.speak(ln.text, job.tgt_lang, sid, speed, dirn)
    finally:
        if ln.take and old is not None:
            synth.seed = old
    try:
        cache.mkdir(parents=True, exist_ok=True)
        np.save(f, np.asarray(a, dtype=np.float32))
    except OSError:
        pass
    return a


def _write_wav(path: Path, a: np.ndarray, sr: int = SR):
    pcm = (np.clip(a, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _ffmpeg(args: list[str]) -> tuple[int, str]:
    flags = 0x08000000 if IS_WINDOWS else 0
    r = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True, errors="replace", creationflags=flags)
    return r.returncode, r.stderr[-400:]


def _write_outputs(job: VoiceJob, track: np.ndarray, mix: bool, video: bool, progress) -> dict:
    lang = LANG_NAMES.get(job.tgt_lang, job.tgt_lang)
    stem = job.stem
    folder = job.path.parent
    folder.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {"folder": str(folder)}
    voice = folder / f"{stem} — {lang} voiceover.wav"
    _write_wav(voice, track)
    out["voice"] = str(voice)
    media = Path(job.media) if job.media else None
    has_media = bool(media and media.exists())
    if job.music.get("file") and Path(job.music["file"]).exists():
        from .music import BedSettings, mix_with_music, write_stereo_wav

        if progress:
            progress(0.95, "Mixing the music bed (follows the voice)…")
        lines = [(ln.start, ln.start + ln.spoken, ln.emotion, ln.intensity) for ln in job.lines if ln.spoken]
        try:
            mm = mix_with_music(track, BedSettings.from_dict(job.music), lines, extra_tail=True)
            mpath = folder / f"{stem} — {lang} voiceover + music.wav"
            write_stereo_wav(mpath, mm)
            out["music_mix"] = str(mpath)
            mp3 = mpath.with_suffix(".mp3")
            if _ffmpeg(["-i", str(mpath), "-c:a", "libmp3lame", "-b:a", "256k", *_meta(job), str(mp3)])[0] == 0:
                out["music_mp3"] = str(mp3)
        except Exception as exc:
            out["music_error"] = str(exc)[:300]
    if mix and has_media and job.keep_background:
        from .music import separate_background, write_stereo_wav

        try:
            if progress:
                progress(0.9, "Removing the original voice, keeping music & effects…")
            bg = separate_background(media)
            n = max(len(bg), len(track))
            v = np.pad(track, (0, n - len(track)))
            bgp = np.pad(bg, ((0, n - len(bg)), (0, 0)))
            from .music import loudness_normalise

            mixed_a = loudness_normalise(bgp * 0.8 + v[:, None], -16.0)
            mixed = folder / f"{stem} — {lang} voiceover + original background.wav"
            write_stereo_wav(mixed, mixed_a)
            out["mix"] = str(mixed)
            if video and _has_video(media):
                mp4 = folder / f"{stem} — {lang} voiceover.mp4"
                code2, err2 = _ffmpeg(["-i", str(media), "-i", str(mixed), "-map", "0:v:0", "-map", "1:a:0", "-c:v",
                                       "copy", "-c:a", "aac", "-b:a", "192k", *_meta(job), "-movflags", "+faststart",
                                       "-shortest", str(mp4)])
                if code2 == 0:
                    out["video"] = str(mp4)
                else:
                    out["video_error"] = err2
            out.update(write_text_outputs(job, folder, stem, lang))
            return out
        except Exception as exc:
            out["background_error"] = str(exc)[:300]
    if mix and has_media:
        if progress:
            progress(0.96, "Mixing over the original (ducked)…")
        mixed = folder / f"{stem} — {lang} voiceover + original.wav"
        code, err = _ffmpeg(["-i", str(media), "-i", str(voice), "-filter_complex",
                             "[0:a]aresample=48000,pan=mono|c0=0.5*c0+0.5*c1[o];[1:a]aresample=48000,asplit=2[v][sc];"
                             "[o][sc]sidechaincompress=threshold=0.015:ratio=10:attack=15:release=450:makeup=1[d];"
                             "[d]volume=0.55[d2];[d2][v]amix=inputs=2:duration=longest:normalize=0[m]",
                             "-map", "[m]", "-ar", "48000", "-ac", "2", str(mixed)])
        if code != 0:  # mono sources: no c1 channel
            code, err = _ffmpeg(["-i", str(media), "-i", str(voice), "-filter_complex",
                                 "[0:a]aresample=48000,aformat=channel_layouts=mono[o];[1:a]aresample=48000,asplit=2[v][sc];"
                                 "[o][sc]sidechaincompress=threshold=0.015:ratio=10:attack=15:release=450:makeup=1[d];"
                                 "[d]volume=0.55[d2];[d2][v]amix=inputs=2:duration=longest:normalize=0[m]",
                                 "-map", "[m]", "-ar", "48000", "-ac", "2", str(mixed)])
        if code == 0:
            out["mix"] = str(mixed)
        else:
            out["mix_error"] = err
        if video and code == 0 and _has_video(media):
            if progress:
                progress(0.98, "Writing the dubbed video…")
            mp4 = folder / f"{stem} — {lang} voiceover.mp4"
            code2, err2 = _ffmpeg(["-i", str(media), "-i", str(mixed), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                                   "-c:a", "aac", "-b:a", "192k", *_meta(job), "-movflags", "+faststart", "-shortest",
                                   str(mp4)])
            if code2 != 0:  # codec not allowed in MP4: re-encode the picture
                code2, err2 = _ffmpeg(["-i", str(media), "-i", str(mixed), "-map", "0:v:0", "-map", "1:a:0", "-c:v",
                                       "libx264", "-crf", "20", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
                                       "-movflags", "+faststart", "-shortest", str(mp4)])
            if code2 == 0:
                out["video"] = str(mp4)
            else:
                out["video_error"] = err2
    out.update(write_text_outputs(job, folder, stem, lang))
    return out


def _meta(job: VoiceJob) -> list[str]:
    """Ownership metadata written into every exported audio/video file."""
    from . import __version__

    return ["-metadata", "copyright=© Infinite Story LLP", "-metadata", "publisher=Infinite Story LLP",
            "-metadata", f"encoded_by=VERBATIM {__version__} — Infinite Story LLP",
            "-metadata", "comment=AI voiceover produced with VERBATIM (Infinite Story LLP)"]


def _has_video(media: Path) -> bool:
    try:
        from .audio import probe

        return bool(probe(media).has_video)
    except Exception:
        return False


def write_text_outputs(job: VoiceJob, folder: Path, stem: str, lang: str) -> dict:
    from .exporters import stamp

    from .texttags import has_tags, plain

    out = {}
    cues = [(s_, e_, plain(t) if has_tags(t) else t) for s_, e_, t in subtitle_cues(job.lines)]
    srt = folder / f"{stem} — {lang}.srt"
    srt.write_text("".join(f"{i}\n{stamp(s, ',')} --> {stamp(e, ',')}\n{t}\n\n" for i, (s, e, t) in enumerate(cues, 1)),
                   encoding="utf-8")
    vtt = folder / f"{stem} — {lang}.vtt"
    vtt.write_text("WEBVTT\n\n" + "".join(f"{stamp(s)} --> {stamp(e)}\n{t}\n\n" for s, e, t in cues), encoding="utf-8")
    txt = folder / f"{stem} — {lang} translation.txt"
    rows = [f"TRANSLATION ({LANG_NAMES.get(job.src_lang, job.src_lang)} → {lang}) OF: {Path(job.media).name or stem}",
            f"Engine: {job.engine}{(' ' + job.model) if job.model else ''} — machine translation, edited lines marked ✎", ""]
    for ln in job.lines:
        rows.append(f"[{stamp(ln.start).split('.')[0]}] {ln.speaker}: {ln.text}{'  ✎' if ln.edited else ''}")
    txt.write_text("\n".join(rows), encoding="utf-8")
    rep = folder / f"{stem} — {lang} timing report.csv"
    with rep.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Line", "Start", "End", "Speaker", "Original", "Translation", "Edited", "Fit", "Speed", "Spoken (s)",
                    "Slot (s)"])
        for ln in job.lines:
            w.writerow([ln.i + 1, stamp(ln.start), stamp(ln.end), ln.speaker, ln.source, ln.text, "yes" if ln.edited else "",
                        ln.fit, ln.speed, ln.spoken, round(ln.end - ln.start, 2)])
    out.update({"srt": str(srt), "vtt": str(vtt), "txt": str(txt), "report": str(rep)})
    return out


def subtitle_cues(lines: list[Line], max_chars: int = 42, max_lines: int = 2) -> list[tuple[float, float, str]]:
    """Translated subtitles: each line split into ≤2×42-character cues, time shared by length."""
    import textwrap

    cues = []
    for ln in lines:
        t = " ".join(ln.text.split())
        if not t:
            continue
        wrapped = textwrap.wrap(t, max_chars) or [t]
        blocks = ["\n".join(wrapped[i:i + max_lines]) for i in range(0, len(wrapped), max_lines)]
        total = sum(len(b) for b in blocks) or 1
        s = ln.start
        span = max(ln.end - ln.start, 0.8 * len(blocks))
        for b in blocks:
            e = s + span * len(b) / total
            cues.append((round(s, 3), round(e, 3), b))
            s = e
    return cues


def _log(job: VoiceJob):
    try:
        from .master_log import MasterLog

        root = Path(job.source_json).parent.parent
        ml = MasterLog(root)
        ml.record_voice_job(job)
        ml.export_excel()
    except Exception:
        pass
