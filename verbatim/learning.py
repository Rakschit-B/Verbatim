# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Learning library (3.8): teach VERBATIM with your own references.

Upload voiceovers, songs, music styles, singing, lyrics, sound effects and your own recordings. Each one is kept
(a copy, in the VERBATIM data folder), analysed, and fed to the part of the app it improves:

  voiceover → a reusable Voiceover style (pace, melody, pauses, tone) + its music bed mood
  song / music / singing → style words for the taste profile (Music and Voiceover beds lean towards them) and a
                           reference track you can pick in Music ("sound like this")
  lyrics → style references for the lyric writer (voice, rhythm, imagery — never copied)
  sfx → available to the SFX lane in Voiceover
  recording → offered to Voice Lab for cloning (with a consent record)

Nothing leaves the computer. Remove an item and it stops influencing anything.
"""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path

KINDS = {
    "voiceover": ("Voiceovers I like", "A voiceover whose delivery you want — pace, warmth, pauses"),
    "song": ("Songs I like", "Finished songs — their sound, beat and singing guide Music"),
    "music": ("Music styles", "Instrumentals, beds, beats — the production you want"),
    "singing": ("Singing styles", "A vocal (or a song) whose singing style you want"),
    "lyrics": ("Lyrics I like", "Lyrics (text) — their voice and imagery guide the writer"),
    "sfx": ("Sound effects", "Whooshes, hits, ambiences for the SFX lane"),
    "recording": ("My recordings", "Your own voice — to clone in Voice Lab (consent needed)"),
}
AUDIO = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff", ".mp4", ".mov", ".mkv", ".webm")
TEXT = (".txt", ".md", ".lrc", ".docx", ".rtf")


def root() -> Path:
    from .platform_info import user_data_dir

    d = user_data_dir() / "learning"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index() -> Path:
    return root() / "index.json"


def items(kind: str | None = None) -> list[dict]:
    try:
        data = json.loads(_index().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = []
    data = [d for d in data if Path(d.get("file", "")).exists()]
    return [d for d in data if kind is None or d.get("kind") == kind]


def _save(data: list[dict]):
    _index().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _read_text(p: Path) -> str:
    if p.suffix.lower() == ".docx":
        import docx

        return "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
    t = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".lrc":
        t = re.sub(r"\[\d+:\d+(?:\.\d+)?\]", "", t)
    return t


def add(path: str | Path, kind: str, notes: str = "", output_dir: str | Path | None = None,
        progress=None) -> dict:
    """Copy, analyse and apply one reference. Returns the stored item."""
    src = Path(path)
    if kind not in KINDS:
        raise ValueError(f"Unknown kind {kind}")
    if kind == "lyrics" and src.suffix.lower() not in TEXT:
        raise ValueError("Lyrics must be a text file (.txt, .md, .lrc or .docx).")
    if kind != "lyrics" and src.suffix.lower() not in AUDIO:
        raise ValueError(f"{src.name} is not an audio or video file.")
    say = progress or (lambda f, m: None)
    iid = uuid.uuid4().hex[:10]
    d = root() / kind
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{iid} {src.name}"
    shutil.copy2(src, dest)
    it = {"id": iid, "kind": kind, "name": src.stem, "file": str(dest), "added": time.strftime("%Y-%m-%d %H:%M"),
          "notes": notes.strip(), "summary": "", "words": [], "applied": []}
    say(0.2, f"Learning from {src.name}…")
    if kind == "voiceover":
        from .voiceover import learn_style

        st = learn_style(str(dest), src.stem[:40])
        it["summary"] = f"Voiceover style “{st.name}” — pace {st.speed:.2f}×, {st.emotion}, music mood {st.mood}"
        it["applied"].append(f"style:{st.name}")
    elif kind in ("song", "music", "singing"):
        from . import refmusic

        a = refmusic.analyse(str(dest))
        it["analysis"] = a
        it["words"] = a.get("words", [])
        it["summary"] = refmusic.describe(a)
        if output_dir:
            from . import taste

            taste.record(output_dir, "learn", ", ".join(it["words"] + ([notes] if notes else [])),
                         {"source": "learning", "item": iid})
            it["applied"].append("taste")
        it["applied"].append("reference")
    elif kind == "lyrics":
        txt = _read_text(dest).strip()
        it["summary"] = f"{len(txt.split())} words · " + (txt.splitlines()[0][:60] if txt else "")
        it["lang"] = _guess_lang(txt)
        it["applied"].append("writer")
    elif kind == "sfx":
        it["summary"] = "Available in Voiceover › SFX lane"
        it["applied"].append("sfx")
    elif kind == "recording":
        it["summary"] = "Open Voice Lab to make a voice from it (a consent record is required)"
    data = items()
    data.insert(0, it)
    _save(data)
    say(1.0, "Learned")
    return it


def remove(iid: str, output_dir: str | Path | None = None):
    data = items()
    it = next((d for d in data if d["id"] == iid), None)
    if not it:
        return
    Path(it["file"]).unlink(missing_ok=True)
    _save([d for d in data if d["id"] != iid])
    if output_dir and "taste" in it.get("applied", []):
        from . import taste

        t = taste.load(output_dir)
        t["events"] = [e for e in t.get("events", []) if e.get("item") != iid]
        taste.path(output_dir).write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")


def _guess_lang(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    if re.search(r"[਀-੿]", text):
        return "pa"
    if re.search(r"[؀-ۿ]", text):
        return "ur"
    return "en"


def lyric_references(language: str = "", n: int = 3) -> list[str]:
    """Most recent lyric references, same language first."""
    its = items("lyrics")
    its.sort(key=lambda d: (d.get("lang") != language, ))
    out = []
    for d in its[:n]:
        try:
            out.append(_read_text(Path(d["file"])))
        except Exception:
            pass
    return out


def references() -> list[dict]:
    """Audio references usable in Music (songs, music styles, singing)."""
    return [d for d in items() if d["kind"] in ("song", "music", "singing")]
