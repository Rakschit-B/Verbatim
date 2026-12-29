# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voiceover Creator: a script becomes two finished files — the voice alone, and the voice with music
(a bed that dips under every word and swells in the pauses).

Delivery styles come built in, and new ones are learned from reference recordings: VERBATIM measures the
reference's pace, pitch movement, loudness and tone colour and turns them into a reusable style."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .platform_info import user_data_dir

BUILTIN = {
    "Warm narrator": {"fx": "Warm & intimate", "speed": 0.97, "emotion": "warm", "intensity": 0.5,
                      "mood": "Warm & hopeful", "about": "Close, friendly, trustworthy — brand stories."},
    "Corporate film": {"fx": "Broadcast narrator", "speed": 1.0, "emotion": "inspiring", "intensity": 0.5,
                       "mood": "Corporate uplifting", "about": "Confident and clear — company films, CSR, AV."},
    "Energetic advert": {"fx": "Bright advert", "speed": 1.08, "emotion": "excited", "intensity": 0.7,
                         "mood": "Energetic advert", "about": "Punchy, bright, upbeat — 15–30 s spots."},
    "Documentary": {"fx": "Broadcast narrator", "speed": 0.94, "emotion": "calm", "intensity": 0.4,
                    "mood": "Calm documentary", "about": "Measured and calm — explainers and films."},
    "Cinematic trailer": {"fx": "Cinematic trailer", "speed": 0.9, "emotion": "serious", "intensity": 0.75,
                          "mood": "Cinematic", "about": "Deep, slow, dramatic — launches and trailers."},
    "Storyteller": {"fx": "Warm & intimate", "speed": 0.95, "emotion": "warm", "intensity": 0.65,
                    "mood": "Indian warmth", "about": "Expressive and personal — heritage and founder stories."},
    "News & radio": {"fx": "Broadcast narrator", "speed": 1.05, "emotion": "neutral", "intensity": 0.45,
                     "mood": "Corporate uplifting", "about": "Crisp and neutral — updates, announcements."},
}


@dataclass
class Style:
    name: str
    fx: str = "Broadcast narrator"
    speed: float = 1.0
    emotion: str = "neutral"
    intensity: float = 0.5
    mood: str = "Warm & hopeful"
    about: str = ""
    reference: str = ""                  # learned from this recording
    stats: dict = field(default_factory=dict)


def styles_dir() -> Path:
    d = user_data_dir() / "voice_styles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def styles() -> list[Style]:
    out = [Style(k, **v) for k, v in BUILTIN.items()]
    for p in sorted(styles_dir().glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append(Style(**{k: v for k, v in d.items() if k in Style.__dataclass_fields__}))
        except (OSError, ValueError, TypeError):
            continue
    return out


def get_style(name: str) -> Style:
    for s in styles():
        if s.name == name:
            return s
    return Style("Warm narrator", **BUILTIN["Warm narrator"])


# ---------------------------------------------------------------------- learning a style from audio
def analyse(a: np.ndarray, sr: int) -> dict:
    """Delivery fingerprint of a recording: speaking rate, pitch movement, loudness, brightness, pauses."""
    from . import fx

    a = a.astype(np.float32)
    hop = int(0.01 * sr)
    n = len(a) // hop
    rms = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    thr = np.percentile(db, 90) - 25
    voiced = db > thr
    # syllable nuclei ≈ peaks of the smoothed energy envelope while voiced
    env = np.convolve(rms, np.ones(7) / 7, mode="same")
    peaks = (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & voiced[1:-1] & (env[1:-1] > np.percentile(env, 60))
    speech_s = max(1.0, voiced.sum() * 0.01)
    rate = float(peaks.sum() / speech_s)                         # syllables per second while speaking
    gaps, run = [], 0
    for v in voiced:
        if not v:
            run += 1
        else:
            if run >= 25:
                gaps.append(run * 0.01)
            run = 0
    pros = fx.prosody_stats(a, sr)
    spec = np.abs(np.fft.rfft(a[: min(len(a), sr * 30)]))
    freqs = np.fft.rfftfreq(min(len(a), sr * 30), 1 / sr)
    centroid = float((spec * freqs).sum() / (spec.sum() + 1e-9))
    return {"syll_per_s": round(rate, 2), "pitch_std_st": round(pros.get("std_st", 0.0), 2),
            "median_hz": round(pros.get("median_hz", 0.0), 1), "loudness_db": round(float(np.median(db[voiced]))
                                                                                      if voiced.any() else -40.0, 1),
            "brightness_hz": round(centroid, 0), "pause_s": round(float(np.mean(gaps)) if gaps else 0.0, 2),
            "speech_ratio": round(float(voiced.mean()), 2)}


def style_from_stats(name: str, st: dict, reference: str = "") -> Style:
    rate = st.get("syll_per_s", 4.5)
    speed = float(np.clip(rate / 7.0, 0.82, 1.2))                 # this detector reads ~7 nuclei/s at natural pace
    move = st.get("pitch_std_st", 2.2)
    emotion = "excited" if rate > 8.0 and move > 3 else "inspiring" if move > 2.8 else "calm" if rate < 5.6 else \
        "warm" if move > 1.8 else "serious"
    intensity = float(np.clip(0.3 + (move - 1.2) / 4.0, 0.3, 0.9))
    bright = st.get("brightness_hz", 1800)
    low = st.get("median_hz", 160) and st.get("median_hz", 160) < 120
    fx = "Cinematic trailer" if low and rate < 6 else "Bright advert" if bright > 2600 else \
        "Warm & intimate" if bright < 1500 else "Broadcast narrator"
    mood = {"excited": "Energetic advert", "inspiring": "Corporate uplifting", "calm": "Calm documentary",
            "warm": "Warm & hopeful", "serious": "Cinematic"}[emotion]
    about = (f"Learned from {Path(reference).name}: {rate:.1f} syllables/s, ±{move:.1f} semitones of melody, "
             f"pauses ~{st.get('pause_s', 0):.1f} s.") if reference else ""
    return Style(name, fx, round(speed, 2), emotion, round(intensity, 2), mood, about, reference, st)


def learn_style(path: str | Path, name: str = "") -> Style:
    from .voicelab import decode

    a = decode(path, 24000, 1)
    a = a.mean(1) if a.ndim > 1 else a
    st = analyse(a, 24000)
    s = style_from_stats(name or Path(path).stem, st, str(path))
    safe = re.sub(r"[^\w\- ]+", "", s.name).strip() or "style"
    (styles_dir() / f"{safe}.json").write_text(json.dumps(asdict(s), ensure_ascii=False, indent=1), encoding="utf-8")
    return s


# ---------------------------------------------------------------------- making the voiceover
@dataclass
class Request:
    script: str
    title: str = "Voiceover"
    lang: str = "en"
    voice: str = ""                      # tts voice id (st:1, cb:st:6, my:…)
    voice_name: str = ""
    style: str = "Warm narrator"
    pace: float = 1.0                    # multiplies the style's pace
    music: str = "generate"              # generate | file | none
    music_file: str = ""
    mood: str = ""                       # bed mood when generating ("" = the style's)
    music_level: float = -20.0           # music under speech (dB)
    quality: str = "studio"
    beats: str = ""                      # 3.8 lanes: a beats style from beats.STYLES ("" = no beats lane)
    beats_bpm: float = 0.0
    sfx: str = ""                        # an SFX pack from beats.PACKS ("" = no SFX lane)
    cast: dict = field(default_factory=dict)   # 3.9 dialogue: speaker name -> voice id (or "char:<id>")
    natural: float = 0.7                 # 3.10 natural delivery: pauses, rise-and-fall (0 = off, 1 = most)
    breaths: bool = True                 # 3.10 soft breaths between thoughts
    delivery: str = ""                   # 3.11 delivery style id (prosody.py): pace, pauses, melody
    flow: bool = True                    # 3.11 HD voices read whole passages


def library_path(output_dir) -> Path:
    d = Path(output_dir) / "Voiceovers"
    d.mkdir(parents=True, exist_ok=True)
    return d / "library.json"


def record(output_dir, item: dict):
    p = library_path(output_dir)
    try:
        items = json.loads(p.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        items = []
    items.insert(0, item)
    p.write_text(json.dumps({"items": items[:2000]}, ensure_ascii=False, indent=1), encoding="utf-8")


def _mp3(wav: Path, title: str) -> str:
    from .dub import _ffmpeg

    mp3 = wav.with_suffix(".mp3")
    code, _ = _ffmpeg(["-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "256k", "-metadata", f"title={title}",
                       "-metadata", "artist=VERBATIM Voiceover", "-metadata", "copyright=© Infinite Story LLP",
                       str(mp3)])
    return str(mp3) if code == 0 and mp3.exists() else ""


def create(req: Request, output_dir, progress=None, synth=None) -> dict:
    """Script → {"voice_wav", "voice_mp3", "music_wav", "music_mp3", "duration", …}."""
    from . import dub
    from .music import BedSettings, mix_with_music, write_stereo_wav
    from .tts import Synth

    say = progress or (lambda f, m: None)
    if not req.script.strip():
        raise ValueError("Write or paste a script first.")
    st = get_style(req.style)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r'[\\/:*?"<>|]+', " ", req.title).strip() or "Voiceover"
    folder = Path(output_dir) / "Voiceovers" / f"{stamp} {safe}"
    folder.mkdir(parents=True, exist_ok=True)
    from . import characters

    script = apply_pronunciations(req.script)
    voice, cstyle = characters.resolve(req.voice) if req.voice else ("", "")
    if cstyle and req.style == "Warm narrator":
        st = get_style(cstyle)
    dialogue = parse_dialogue(script) if req.cast else []
    plain = "\n\n".join(t for _, t in dialogue) if dialogue else script
    job = dub.new_script_job(plain, req.lang, safe, folder, req.lang)
    job.voices = {"Narrator": voice} if voice else {}
    if dialogue:          # one line per spoken turn, each with its own voice
        job.lines = []
        t = 0.0
        for k, (spk, text) in enumerate(dialogue):
            dur = max(1.0, len(text) / dub.CHARS_PER_SEC.get(req.lang, 15.0))
            job.lines.append(dub.Line(k, round(t, 3), round(t + dur, 3), spk, text, text=text))
            t += dur + 0.35
        job.paragraph_ends = list(range(len(job.lines)))
        job.duration = t
        job.voices = {spk: characters.resolve(v)[0] for spk, v in req.cast.items()}
    job.speed = float(np.clip(st.speed * req.pace, 0.75, 1.3))
    job.fx_preset = st.fx
    job.quality = req.quality
    job.natural, job.breaths = float(req.natural), bool(req.breaths)
    job.style, job.flow = req.delivery, bool(req.flow)
    if dialogue and req.flow:                   # 3.12: Drama 3 voices whole scenes when a Fish server is up
        try:
            from . import hdvoice

            job.scene = hdvoice.scene_ready(req.lang)
        except Exception:  # noqa: BLE001
            job.scene = False
    for ln in job.lines:                          # the style is the baseline; the text adds the colour
        ln.emotion, ln.intensity = st.emotion, st.intensity
    try:
        dub.direct_job(job, None, only_empty=False)
        for ln in job.lines:                      # keep the style's character, let the text vary strength
            if ln.emotion in ("neutral", ""):
                ln.emotion = st.emotion
            ln.intensity = round(0.5 * ln.intensity + 0.5 * st.intensity, 2)
    except Exception:
        pass
    apply_tags(job)
    say(0.03, f"Voicing in “{st.name}” style…")
    out = dub.render(job, synth or Synth(progress=lambda f, m: say(0.05 + 0.6 * f, m), quality=req.quality),
                     lambda f, m: say(0.05 + 0.65 * f, m), mix=False, video=False)
    voice_wav = Path(out["voice"])
    res = {"folder": str(folder), "voice_wav": str(voice_wav), "style": st.name, "duration": job.duration}
    res["voice_mp3"] = _mp3(voice_wav, f"{req.title} (voice)")
    if len(job.paragraph_ends) >= 2:                  # 3.12: long reads also come as a chaptered audiobook
        try:
            res["audiobook"] = str(audiobook(voice_wav, job, req.title))
        except Exception:  # noqa: BLE001 — an extra; never fail the voiceover for it
            pass
    from . import mixer

    sess = mixer.Session(str(folder), req.title, duck_db=float(min(-4.0, req.music_level + 8.0)))
    sess.set_lane("voice", str(voice_wav), f"{req.voice_name or ('Dialogue' if dialogue else 'Voice')} · {st.name}")
    secs = job.duration + 7.0
    if req.music != "none":
        say(0.75, "Scoring the music lane…")
        if req.music == "file" and req.music_file:
            sess.set_lane("music", req.music_file, "File: " + Path(req.music_file).name)
        else:
            make_music_lane(sess, req.mood or st.mood, secs, seed=len(req.script))
    if req.beats:
        say(0.8, "Laying the beats lane…")
        make_beats_lane(sess, req.beats, secs, req.beats_bpm)
    if req.sfx:
        say(0.84, "Placing sound effects…")
        make_sfx_lane(sess, req.sfx)
    if len(sess.lanes) > 1:
        say(0.88, "Mixing the lanes…")
        mx = mixer.render(sess, lambda f, m: say(0.88 + 0.09 * f, m))
        res["music_wav"], res["music_mp3"] = mx["mix_wav"], mx["mix_mp3"]
        res["stems"] = mx["stems"]
    else:
        sess.save()
    res["session"] = str(sess.path)
    say(0.98, "Saving…")
    files = {"Voice only (MP3)": res.get("voice_mp3", ""), "Voice only (WAV)": res["voice_wav"],
             "Full mix (MP3)": res.get("music_mp3", ""), "Full mix (WAV)": res.get("music_wav", ""),
             "Audiobook (M4B, chapters)": res.get("audiobook", "")}
    record(output_dir, {"id": uuid.uuid4().hex[:12], "title": req.title, "voice_name": req.voice_name,
                        "style": st.name, "created": datetime.now().isoformat(timespec="seconds"),
                        "duration": job.duration, "files": {k: v for k, v in files.items() if v},
                        "script": req.script[:4000], "lang": req.lang})
    res["files"] = {k: v for k, v in files.items() if v}
    say(1.0, "Voiceover ready.")
    return res


# ------------------------------------------------------------------ 3.8 lanes: make or replace one lane

def make_music_lane(sess, mood: str, seconds: float, seed: int = 7):
    from . import beds, mixer

    bed = beds.generate(mood, seconds, seed=seed)
    f = Path(sess.folder) / f"lane — music ({mood.replace('/', ' ')}, {seed}).wav"
    mixer.write(f, bed)
    return sess.set_lane("music", str(f), f"Composed bed · {mood}")


def make_beats_lane(sess, style: str, seconds: float, bpm: float = 0.0, seed: int = 3):
    from . import beats, mixer

    a = beats.generate_beats(style, seconds, bpm or None, seed)
    f = Path(sess.folder) / f"lane — beats ({style}, {seed}).wav"
    mixer.write(f, a)
    b = bpm or beats.STYLES.get(style, {}).get("bpm", 0)
    return sess.set_lane("beats", str(f), f"{style} · {b:.0f} BPM", loop=False)


def make_sfx_lane(sess, pack: str, seed: int = 1):
    from . import beats, mixer
    from .voicelab import read_wav

    vl = sess.lane("voice")
    if not vl:
        raise ValueError("Make the voice first — effects are placed around it.")
    v, sr = read_wav(Path(vl.file))
    a = beats.auto_sfx(v, sr, pack, len(v) / sr + sess.tail + 1)
    f = Path(sess.folder) / f"lane — sfx ({pack.replace('/', ' ')}).wav"
    mixer.write(f, a)
    return sess.set_lane("sfx", str(f), f"SFX · {pack}", duck=False)


def lane_seconds(sess) -> float:
    from .voicelab import read_wav

    vl = sess.lane("voice")
    if vl and Path(vl.file).exists():
        v, sr = read_wav(Path(vl.file))
        return len(v) / sr + 7.0
    return 60.0


# ------------------------------------------------------------------ 3.9: dialogue, audio tags, pronunciations

_TURN = re.compile(r"^\s*([A-Za-z\u0900-\u097F][\w .'\u0900-\u097F-]{0,30}?)\s*[:：]\s*(.+)$")


def parse_dialogue(script: str) -> list[tuple[str, str]]:
    """'Riya: Hello!' lines → [(speaker, text)]. Lines without a name continue the previous speaker."""
    out: list[tuple[str, str]] = []
    for raw in script.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _TURN.match(line)
        if m and not m.group(1).lower().startswith(("http", "note")):
            out.append((m.group(1).strip(), m.group(2).strip()))
        elif out:
            out[-1] = (out[-1][0], out[-1][1] + " " + line)
        else:
            out.append(("Narrator", line))
    return out


def speakers(script: str) -> list[str]:
    seen = []
    for s, _ in parse_dialogue(script):
        if s not in seen:
            seen.append(s)
    return seen


TAG_EMOTION = {"whisper": "whisper", "whispers": "whisper", "whispering": "whisper", "excited": "excited",
               "happy": "joyful", "happily": "joyful", "joyful": "joyful", "laughing": "joyful", "sad": "sad",
               "sadly": "sad", "sorrowful": "sad", "calm": "calm", "calmly": "calm", "warm": "warm",
               "warmly": "warm", "serious": "serious", "seriously": "serious", "urgent": "urgent",
               "urgently": "urgent", "hopeful": "inspiring", "inspiring": "inspiring", "neutral": "neutral"}
_TAG = re.compile(r"^\s*\[([a-zA-Z ]{2,24})\]\s*")


def apply_tags(job):
    """ElevenLabs-v3-style inline direction: a line that starts with [whisper], [excited], [sad]… is performed
    that way. The tag is removed from the spoken text (HD voices also receive it as an acting tag)."""
    for ln in job.lines:
        src = ln.text or ln.source
        m = _TAG.match(src)
        if not m:
            continue
        emo = TAG_EMOTION.get(m.group(1).strip().lower())
        clean = src[m.end():]
        ln.source = _TAG.sub("", ln.source, count=1)
        ln.text = clean
        if emo:
            ln.emotion, ln.intensity = emo, max(0.6, float(getattr(ln, "intensity", 0.5) or 0.5))


def pron_path() -> Path:
    from .platform_info import user_data_dir

    return user_data_dir() / "pronunciations.json"


def pronunciations() -> dict:
    try:
        return json.loads(pron_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_pronunciations(d: dict):
    pron_path().write_text(json.dumps({k: v for k, v in d.items() if k.strip() and v.strip()}, ensure_ascii=False,
                                      indent=1), encoding="utf-8")


def apply_pronunciations(text: str, table: dict | None = None) -> str:
    """Pronunciation dictionary (like ElevenLabs'): 'DDL' → 'D D L', 'Rakschit' → 'Rak-shit'."""
    for word, say in sorted((table if table is not None else pronunciations()).items(), key=lambda x: -len(x[0])):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", say, text, flags=re.I)
    return text



def audiobook(wav: Path, job, title: str) -> Path:
    """Voice WAV → M4B (AAC) with a chapter per paragraph (Apple Books, VLC, most podcast players)."""
    from .dub import _ffmpeg

    starts = [0.0]
    for k in job.paragraph_ends:
        nxt = k + 1
        if nxt < len(job.lines) and job.lines[nxt].text.strip():
            starts.append(float(job.lines[nxt].start))
    end = float(job.duration or (job.lines[-1].end if job.lines else 0))
    meta = [";FFMETADATA1", f"title={title}", "artist=Infinite Story · VERBATIM"]
    for i, s0 in enumerate(starts):
        e0 = starts[i + 1] if i + 1 < len(starts) else end
        if e0 - s0 < 0.5:
            continue
        first = next((ln.text for ln in job.lines if ln.start >= s0 - 0.01 and ln.text.strip()), "")
        name = (first[:48] + "…") if len(first) > 48 else first
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(s0 * 1000)}", f"END={int(e0 * 1000)}",
                 f"title=Chapter {i + 1}" + (f" — {name}" if name else "")]
    mf = wav.with_suffix(".chapters.txt")
    mf.write_text("\n".join(meta) + "\n", encoding="utf-8")
    out = wav.with_name(f"{title} — audiobook.m4b")
    rc, err = _ffmpeg(["-i", str(wav), "-i", str(mf), "-map_metadata", "1", "-map_chapters", "1", "-c:a", "aac",
                       "-b:a", "128k", "-movflags", "+faststart", str(out)])
    mf.unlink(missing_ok=True)
    if rc != 0:
        raise RuntimeError(err[-300:])
    return out
