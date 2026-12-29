# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Inline performance tags (3.12) — typed in the script, honoured by every engine.

  [pause]  [pause 500ms]  [pause 1.5s]      a silence of that length (default 0.6 s)
  [slow]…[/slow]   [fast]…[/fast]           read that phrase slower / faster
  [emphasis]…[/emphasis]                    a touch slower and louder
  [spell]GPU[/spell]                        letter by letter: "G P U"
  [[GPU|gee pee you]]                       say it this way (one-off pronunciation)
  [laugh] [sigh] [breath] …                 kept for engines that perform them (Fish S2 Pro), removed elsewhere

Line-level emotion tags ([whisper], [excited] at the start of a line) keep working as before.
"""
from __future__ import annotations

import re

import numpy as np

PERFORM = {"laugh", "laughing", "laughs", "sigh", "sighs", "breath", "breathes", "gasp", "chuckle", "cough",
           "clears throat", "sniff", "giggle", "groan", "inhale", "exhale"}
_TOKEN = re.compile(r"\[\[([^\]|]+)\|([^\]]+)\]\]|\[(/?)([a-z ]+?)(?:\s+([\d.]+)\s*(ms|s)?)?\]", re.I)
SPEED = {"slow": 0.82, "fast": 1.18, "emphasis": 0.9}


def has_tags(text: str) -> bool:
    return bool(_TOKEN.search(text or ""))


def parse(text: str, keep_perform: bool = False) -> list[tuple]:
    """→ [("say", text, speed, gain), ("pause", seconds), …]"""
    out: list[tuple] = []
    stack: list[str] = []
    pos = 0
    buf = ""

    def flush():
        nonlocal buf
        t = re.sub(r"\s+", " ", buf).strip()
        if t and not re.search(r"\w", re.sub(r"\[[^\]]*\]", "", t)):   # punctuation or a lone tag: no new take
            if out and out[-1][0] == "say" and re.search(r"\w", t) is None:
                sep = "" if t[:1] in ".,;:!?।…)" else " "
                out[-1] = ("say", out[-1][1] + sep + t, out[-1][2], out[-1][3])
            t = ""
        if t:
            sp, gain = 1.0, 1.0
            for s in stack:
                sp *= SPEED.get(s, 1.0)
                if s == "emphasis":
                    gain = 1.15
            if "spell" in stack:
                t = " ".join(ch for ch in t if not ch.isspace())
            out.append(("say", t, sp, gain))
        buf = ""

    for m in _TOKEN.finditer(text):
        buf += text[pos:m.start()]
        pos = m.end()
        if m.group(1):                                   # [[word|reading]]
            buf += m.group(2)
            continue
        closing, name, num, unit = m.group(3), (m.group(4) or "").strip().lower(), m.group(5), m.group(6)
        if name == "pause":
            flush()
            sec = 0.6
            if num:
                sec = float(num) / (1000 if (unit or "ms").lower() == "ms" and float(num) > 20 else 1)
                if unit and unit.lower() == "s":
                    sec = float(num)
            out.append(("pause", max(0.05, min(8.0, sec))))
        elif name in SPEED or name == "spell":
            flush()
            if closing:
                if name in stack:
                    stack.remove(name)
            else:
                stack.append(name)
        elif name in PERFORM:
            if keep_perform:
                buf += m.group(0)
        else:
            buf += m.group(0)                            # unknown: leave for the engine (e.g. emotion tags)
    buf += text[pos:]
    flush()
    return out


def render(text: str, speak, sr: int, keep_perform: bool = False) -> np.ndarray:
    """speak(text, speed_multiplier) → mono float32 at sr. Joins the pieces with the requested pauses."""
    parts = []
    for item in parse(text, keep_perform):
        if item[0] == "pause":
            parts.append(np.zeros(int(item[1] * sr), dtype=np.float32))
        else:
            a = np.asarray(speak(item[1], item[2]), dtype=np.float32) * item[3]
            parts.append(np.clip(a, -1, 1))
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def plain(text: str) -> str:
    """The words only (subtitles, review transcripts)."""
    return " ".join(i[1] for i in parse(text) if i[0] == "say")
