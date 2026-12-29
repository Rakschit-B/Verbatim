# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Video Maker (3.12): topic → script → footage → voiceover → subtitles → music → finished video.

The idea comes from MoneyPrinterTurbo (MIT, © 2024 Harry); the pipeline here is VERBATIM's own and uses its own
voices (including learned and HD voices, delivery styles), music beds, subtitles and FFmpeg.

1. Script — your own, or written from a topic by the offline writer (Gemma, on this computer) or Claude.
2. Footage terms — two or three stock-search phrases per paragraph (the writer picks them; a keyword fallback).
3. Footage — your own folder of videos/images (brand assets, shoots), and/or free stock from Pexels and Pixabay
   (free API keys; their licences allow commercial use without attribution — a credits file is kept anyway).
4. Voice — a full VERBATIM voiceover (any voice, delivery style, music bed and ducking).
5. Picture — clips cut to the length of each spoken line, cropped or letterboxed to 9:16, 16:9 or 1:1,
   photos given a slow zoom, optional dip transitions.
6. Subtitles — burned in (big, outlined, bottom or centre) and also saved as .srt.
Batch: several versions of the same video with different footage picks.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ASPECTS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
KEYRING = {"pexels": ("VERBATIM", "pexels-api-key"), "pixabay": ("VERBATIM", "pixabay-api-key")}


@dataclass
class VideoRequest:
    topic: str = ""
    script: str = ""                     # your own script (skips writing)
    title: str = "Video"
    lang: str = "en"
    seconds: int = 45                    # target length when writing from a topic
    tone: str = "engaging, clear, confident"
    writer: str = "offline"              # offline | claude
    aspect: str = "9:16"
    fit: str = "crop"                    # crop | letterbox
    sources: list = field(default_factory=lambda: ["local", "pexels"])
    local_folder: str = ""
    clip_seconds: float = 4.0            # longest a single shot stays on screen
    transition: str = "cut"              # cut | dip
    voice: str = ""
    voice_name: str = ""
    delivery: str = ""
    style: str = "Warm narrator"
    music: str = "generate"              # generate | file | none
    music_file: str = ""
    mood: str = ""
    subtitles: bool = True
    sub_position: str = "bottom"         # bottom | middle
    sub_size: int = 0                    # 0 = automatic (≈ 5 % of the height)
    sub_color: str = "#FFFFFF"
    sub_outline: str = "#000000"
    variants: int = 1
    seed: int = 0


# ------------------------------------------------------------------ keys
def get_key(provider: str) -> str:
    try:
        import keyring

        return keyring.get_password(*KEYRING[provider]) or ""
    except Exception:  # noqa: BLE001
        return ""


def set_key(provider: str, key: str):
    import keyring

    keyring.set_password(*KEYRING[provider], key.strip())


# ------------------------------------------------------------------ 1–2: script and search terms
def _write(system: str, prompt: str, writer: str, n: int = 900, temperature: float = 0.8) -> str:
    if writer == "claude":
        from .translate import ClaudeTranslator

        return ClaudeTranslator()._call(system, prompt, temperature=temperature)
    from . import llm
    from .lyrics import WRITER_MODEL

    server = llm.ensure_server()
    model = llm.ensure_model(WRITER_MODEL)
    with llm.LlamaServer(model, server, ctx=4096) as srv:
        return srv.complete(f"<start_of_turn>user\n{system}\n\n{prompt}<end_of_turn>\n<start_of_turn>model\n",
                            n_predict=n, temperature=temperature)


def write_script(req: VideoRequest) -> str:
    from .translate import LANG_NAMES

    words = int(req.seconds * (2.5 if req.lang == "en" else 2.2))
    system = ("You write voiceover scripts for short brand and explainer videos at a creative agency. Spoken, "
              "vivid, accurate; no hashtags, emojis, stage directions, headings or scene labels.")
    prompt = (f"Write a voiceover script of about {words} words in {LANG_NAMES.get(req.lang, req.lang)} about: "
              f"{req.topic}\nTone: {req.tone}.\nOpen with a hook in the first sentence. Use 3–6 short paragraphs "
              f"separated by a blank line. Return only the script text.")
    text = _write(system, prompt, req.writer)
    return clean_script(text)


def clean_script(text: str) -> str:
    text = re.sub(r"(?im)^\s*(\*\*?)?(scene|shot|visual|narrator|voiceover|vo|title)\b[^:\n]*:\s*", "", text)
    text = re.sub(r"[*#_`]+", "", text)
    text = re.sub(r"\[[^\]]*(music|sfx|cut|scene|visual)[^\]]*\]", "", text, flags=re.I)
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return "\n\n".join(paras)


def search_terms(script: str, writer: str = "offline") -> list[list[str]]:
    """Per paragraph: 2–3 short English phrases a stock-footage search understands."""
    paras = [p for p in script.split("\n\n") if p.strip()]
    try:
        prompt = ("For each numbered paragraph give 3 short English stock-footage search phrases (1–3 words, "
                  "concrete visuals, no brand names). Answer only JSON: a list of lists.\n\n" +
                  "\n".join(f"{i + 1}. {p}" for i, p in enumerate(paras)))
        raw = _write("You pick stock footage for video editors.", prompt, writer, n=400, temperature=0.3)
        m = re.search(r"\[[\s\S]*\]", raw)
        data = json.loads(m.group(0)) if m else []
        if len(data) == len(paras) and all(isinstance(x, list) and x for x in data):
            return [[str(t).strip() for t in x[:3] if str(t).strip()] for x in data]
    except Exception:  # noqa: BLE001
        pass
    return [keywords(p) for p in paras]


_STOP = set("""a an the and or but if of to in on at for with from by as is are was were be been it its this that
these those you your we our they their he she his her them us i me my not no so do does did have has had can will
would should could just more most very than then there here what when where which who why how into about over
also every each any some all one two three like make makes made get gets""".split())


def keywords(text: str, n: int = 3) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text.lower()) if w not in _STOP]
    freq: dict[str, int] = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    out = [w for w, _ in sorted(freq.items(), key=lambda x: (-x[1], words.index(x[0])))][:n]
    return out or ["city", "people", "technology"]


# ------------------------------------------------------------------ 3: footage
@dataclass
class Clip:
    path: str
    kind: str                       # video | image
    source: str                     # local | pexels | pixabay
    credit: str = ""
    duration: float = 0.0
    width: int = 0
    height: int = 0


def cache_dir(output_dir) -> Path:
    d = Path(output_dir) / "Video Maker" / ".footage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def local_clips(folder: str) -> list[Clip]:
    out = []
    if not folder or not Path(folder).exists():
        return out
    for p in sorted(Path(folder).rglob("*")):
        ext = p.suffix.lower()
        if ext in VIDEO_EXT:
            out.append(Clip(str(p), "video", "local"))
        elif ext in IMAGE_EXT:
            out.append(Clip(str(p), "image", "local"))
    return out


def _orientation(aspect: str) -> str:
    w, h = ASPECTS[aspect]
    return "portrait" if h > w else "landscape" if w > h else "square"


def pexels(term: str, aspect: str, key: str, per_page: int = 8) -> list[dict]:
    import requests

    r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key}, timeout=30,
                     params={"query": term, "per_page": per_page, "orientation": _orientation(aspect)})
    r.raise_for_status()
    tw, th = ASPECTS[aspect]
    out = []
    for v in r.json().get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("link") and f.get("width")]
        if not files:
            continue
        good = [f for f in files if min(f["width"], f["height"]) >= min(tw, th) * 0.66] or files
        f = min(good, key=lambda f: abs(f["width"] * f["height"] - tw * th))
        out.append({"url": f["link"], "id": f"pexels-{v['id']}", "duration": v.get("duration", 0),
                    "width": f["width"], "height": f["height"],
                    "credit": f"{v.get('user', {}).get('name', 'Pexels')} — {v.get('url', '')}"})
    return out


def pixabay(term: str, aspect: str, key: str, per_page: int = 8) -> list[dict]:
    import requests

    r = requests.get("https://pixabay.com/api/videos/", timeout=30,
                     params={"key": key, "q": term, "per_page": max(3, per_page), "safesearch": "true"})
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        vids = h.get("videos", {})
        f = vids.get("large") or vids.get("medium") or vids.get("small")
        if not f or not f.get("url"):
            continue
        out.append({"url": f["url"], "id": f"pixabay-{h['id']}", "duration": h.get("duration", 0),
                    "width": f.get("width", 0), "height": f.get("height", 0),
                    "credit": f"{h.get('user', 'Pixabay')} — {h.get('pageURL', '')}"})
    return out


def stock(terms: list[str], req: VideoRequest, output_dir, need: int, progress=None) -> list[Clip]:
    from .download import fetch

    found: list[dict] = []
    for prov in ("pexels", "pixabay"):
        if prov not in req.sources:
            continue
        key = get_key(prov)
        if not key:
            continue
        for t in terms:
            try:
                found += (pexels if prov == "pexels" else pixabay)(t, req.aspect, key)
            except Exception:  # noqa: BLE001 — one failed search should not stop the video
                continue
    seen, clips = set(), []
    rnd = random.Random(req.seed or hash(tuple(terms)) & 0xFFFF)
    rnd.shuffle(found)
    for f in found:
        if f["id"] in seen or len(clips) >= need:
            continue
        seen.add(f["id"])
        dest = cache_dir(output_dir) / f"{f['id']}.mp4"
        if not dest.exists():
            try:
                fetch(f["url"], dest, None, f["id"])
            except Exception:  # noqa: BLE001
                continue
        clips.append(Clip(str(dest), "video", f["id"].split("-")[0], f["credit"], float(f.get("duration") or 0),
                          int(f.get("width") or 0), int(f.get("height") or 0)))
    return clips


# ------------------------------------------------------------------ 5: picture
def _vf(aspect: str, fit: str, fps: int = 30) -> str:
    w, h = ASPECTS[aspect]
    if fit == "letterbox":
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,"
                f"setsar=1,fps={fps},format=yuv420p")
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},format=yuv420p"


def _probe_seconds(path: str) -> float:
    import subprocess

    from .platform_info import ffmpeg_path

    r = subprocess.run([ffmpeg_path(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def render_shot(clip: Clip, seconds: float, out: Path, aspect: str, fit: str, dip: bool, offset: float = 0.0):
    """One shot of exactly `seconds`, silent, at the target size."""
    from .dub import _ffmpeg

    w, h = ASPECTS[aspect]
    vf = _vf(aspect, fit)
    if dip:
        vf += f",fade=t=in:st=0:d=0.25,fade=t=out:st={max(0.0, seconds - 0.25):.3f}:d=0.25"
    if clip.kind == "image":
        frames = int(seconds * 30)
        zoom = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
                f"zoompan=z='min(zoom+0.0009,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}"
                f":fps=30,setsar=1,format=yuv420p")
        if dip:
            zoom += f",fade=t=in:st=0:d=0.25,fade=t=out:st={max(0.0, seconds - 0.25):.3f}:d=0.25"
        args = ["-loop", "1", "-i", clip.path, "-t", f"{seconds:.3f}", "-vf", zoom]
    else:
        args = ["-ss", f"{offset:.3f}", "-stream_loop", "-1", "-i", clip.path, "-t", f"{seconds:.3f}", "-vf", vf]
    rc, err = _ffmpeg([*args, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30",
                       str(out)])
    if rc != 0:
        raise RuntimeError(f"Could not use {Path(clip.path).name}: {err[-200:]}")


def plan_shots(cues: list[tuple[float, float, str]], total: float, clip_seconds: float) -> list[tuple[float, float, int]]:
    """Shots covering the whole voiceover: cut at line boundaries, no shot longer than clip_seconds.
    Returns (start, end, paragraph-ish index for footage choice)."""
    bounds = sorted({0.0, total} | {round(s, 3) for s, _e, _t in cues if 0 < s < total})
    shots = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        n = max(1, int((b - a) / clip_seconds + 0.999))
        step = (b - a) / n
        for k in range(n):
            shots.append((a + k * step, a + (k + 1) * step, i))
    merged: list[list] = []
    for s in shots:                                     # no flash frames: join shots shorter than 1.2 s
        if merged and s[1] - s[0] < 1.2:
            merged[-1][1] = s[1]
        else:
            merged.append(list(s))
    return [tuple(m) for m in merged]


# ------------------------------------------------------------------ 6: subtitles
def _ass_color(hexcol: str) -> str:
    h = hexcol.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def write_ass(cues, path: Path, req: VideoRequest):
    w, h = ASPECTS[req.aspect]
    size = req.sub_size or int(h * (0.045 if h > w else 0.055))
    align = 2 if req.sub_position == "bottom" else 5
    margin = int(h * (0.12 if h > w else 0.07)) if align == 2 else 0
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour,"
            " Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Arial,%d,%s,%s,%s,&H64000000,-1,0,0,0,100,100,0,0,1,%d,1,%d,%d,%d,%d,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            % (w, h, size, _ass_color(req.sub_color), _ass_color(req.sub_color), _ass_color(req.sub_outline),
               max(2, size // 14), align, int(w * 0.07), int(w * 0.07), margin))

    def ts(t):
        hh, rem = divmod(max(0.0, t), 3600)
        mm, ss = divmod(rem, 60)
        return f"{int(hh)}:{int(mm):02d}:{ss:05.2f}"
    lines = []
    for s, e, t in cues:
        txt = re.sub(r"\s+", " ", t).strip().replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{ts(s)},{ts(e)},Default,,0,0,0,,{_wrap(txt, 32 if h > w else 48)}")
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def _wrap(text: str, width: int) -> str:
    words, rows, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + len(w) + 1 > width:
            rows.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        rows.append(cur)
    return "\\N".join(rows)


def read_srt(path: Path) -> list[tuple[float, float, str]]:
    def t(x):
        h, m, s = x.replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    out = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8").strip()):
        rows = block.strip().splitlines()
        if len(rows) >= 3 and "-->" in rows[1]:
            a, b = [x.strip() for x in rows[1].split("-->")]
            out.append((t(a), t(b), " ".join(rows[2:])))
    return out


def has_filter(name: str) -> bool:
    import subprocess

    from .platform_info import ffmpeg_path

    r = subprocess.run([ffmpeg_path(), "-hide_banner", "-filters"], capture_output=True, text=True)
    return f" {name} " in r.stdout


# ------------------------------------------------------------------ the whole video
def make(req: VideoRequest, output_dir, progress=None, synth=None) -> dict:
    from . import voiceover
    from .dub import _ffmpeg

    say = progress or (lambda f, m: None)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r'[\\/:*?"<>|]+', " ", req.title).strip() or "Video"
    folder = Path(output_dir) / "Video Maker" / f"{stamp} {safe}"
    folder.mkdir(parents=True, exist_ok=True)
    from . import storage

    storage.mark_running(folder)
    try:
        say(0.02, "Writing the script…" if not req.script.strip() else "Reading your script…")
        script = clean_script(req.script) if req.script.strip() else write_script(req)
        if not script.strip():
            raise RuntimeError("The script is empty.")
        (folder / "script.txt").write_text(script, encoding="utf-8")
        say(0.10, "Choosing footage…")
        terms = search_terms(script, req.writer) if "pexels" in req.sources or "pixabay" in req.sources else \
            [keywords(p) for p in script.split("\n\n")]
        say(0.15, "Recording the voiceover…")
        vres = voiceover.create(voiceover.Request(script=script, title=safe, lang=req.lang, voice=req.voice,
                                                  voice_name=req.voice_name, style=req.style, music=req.music,
                                                  music_file=req.music_file, mood=req.mood, delivery=req.delivery),
                                str(output_dir), lambda f, m: say(0.15 + 0.35 * f, m), synth=synth)
        audio = vres.get("music_wav") or vres["voice_wav"]
        total = float(vres.get("duration") or _probe_seconds(audio))
        srt = next(Path(vres["folder"]).rglob("*.srt"), None)
        cues = read_srt(srt) if srt else [(0.0, total, script)]
        shots = plan_shots(cues, total, req.clip_seconds)
        # paragraph of each shot (for its footage terms): which cue does the shot start in
        para_of_cue = _cue_paragraphs(cues, script)
        own = local_clips(req.local_folder) if "local" in req.sources else []
        results = []
        for v in range(max(1, int(req.variants))):
            rnd = random.Random((req.seed or 7) * 1009 + v)
            say(0.5, f"Finding footage{f' for version {v + 1}' if req.variants > 1 else ''}…")
            pools: dict[int, list[Clip]] = {}
            for pi, tset in enumerate(terms):
                n_need = sum(1 for s in shots if para_of_cue.get(_cue_at(cues, s[0]), 0) == pi) + 1
                stock_clips = stock(tset, VideoRequest(**{**asdict(req), "seed": req.seed + v * 31}), output_dir,
                                    n_need) if ("pexels" in req.sources or "pixabay" in req.sources) else []
                pools[pi] = stock_clips
            used: set[str] = set()
            vdir = folder / (f"version {v + 1}" if req.variants > 1 else ".")
            tmp = folder / f".shots-{v}"
            tmp.mkdir(exist_ok=True)
            parts, credits = [], []
            for k, (a, b, _i) in enumerate(shots):
                say(0.55 + 0.35 * (k / max(1, len(shots))) / max(1, req.variants) + 0.35 * v / max(1, req.variants),
                    f"Cutting shot {k + 1} of {len(shots)}…")
                pi = para_of_cue.get(_cue_at(cues, a), 0)
                pool = [c for c in pools.get(pi, []) if c.path not in used] or \
                    [c for c in own if c.path not in used] or pools.get(pi, []) + own
                if not pool:
                    pool = [c for p in pools.values() for c in p] or own
                if not pool:
                    raise RuntimeError("No footage: add a folder of your own clips, or a Pexels / Pixabay key "
                                       "(Settings in Video Maker).")
                clip = pool[rnd.randrange(len(pool))] if (own and not pools.get(pi)) else pool[0]
                used.add(clip.path)
                out = tmp / f"shot-{k:03d}.mp4"
                dur = _probe_seconds(clip.path) if clip.kind == "video" else 0
                off = rnd.uniform(0, max(0.0, dur - (b - a) - 0.2)) if dur > (b - a) + 1 else 0.0
                render_shot(clip, b - a, out, req.aspect, req.fit, req.transition == "dip", off)
                parts.append(out)
                if clip.credit:
                    credits.append(f"{clip.source}: {clip.credit}")
            lst = tmp / "list.txt"
            lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
            vdir.mkdir(parents=True, exist_ok=True)
            final = vdir / f"{safe}{f' v{v + 1}' if req.variants > 1 else ''} — {req.aspect.replace(':', 'x')}.mp4"
            say(0.9, "Putting it together…")
            vf = []
            sub_srt = vdir / f"{safe}.srt"
            if srt:
                shutil.copy(srt, sub_srt)
            if req.subtitles and cues and has_filter("subtitles"):
                ass = tmp / "subs.ass"
                write_ass(cues, ass, req)
                vf = ["-vf", f"subtitles='{_ff_escape(ass)}'"]
            rc, err = _ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio), *vf,
                               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                               "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final)])
            if rc != 0:
                raise RuntimeError("Could not assemble the video: " + err[-300:])
            if credits:
                (vdir / "footage credits.txt").write_text("\n".join(dict.fromkeys(credits)) + "\n", encoding="utf-8")
            shutil.rmtree(tmp, ignore_errors=True)
            results.append(str(final))
        meta = {"title": req.title, "script": script, "terms": terms, "videos": results, "voiceover": vres["folder"],
                "request": asdict(req), "made": stamp}
        (folder / "video.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        say(1.0, "Video ready")
        return {"folder": str(folder), "videos": results, "script": script, "duration": total,
                "files": {f"Video {i + 1}" if len(results) > 1 else "Video": p for i, p in enumerate(results)}}
    finally:
        storage.mark_running(folder, False)


def _ff_escape(p: Path) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _cue_at(cues, t: float) -> int:
    for i, (s, e, _x) in enumerate(cues):
        if s - 0.01 <= t < e + 0.01:
            return i
    return max(0, len(cues) - 1)


def _cue_paragraphs(cues, script: str) -> dict[int, int]:
    """Which paragraph each subtitle cue belongs to (by running text position)."""
    paras = [p for p in script.split("\n\n") if p.strip()]
    ends, acc = [], 0
    for p in paras:
        acc += len(re.sub(r"\W", "", p))
        ends.append(acc)
    out, pos = {}, 0
    for i, (_s, _e, t) in enumerate(cues):
        pos += len(re.sub(r"\W", "", t))
        out[i] = next((k for k, e in enumerate(ends) if pos <= e + 3), len(paras) - 1)
    return out
