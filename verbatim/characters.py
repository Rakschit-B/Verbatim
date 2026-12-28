# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Voice characters (3.9): a named, reusable voice — who it is (gender, age, country/accent, tone) and which voice
performs it (a studio voice, an HD designed voice, or one learned from consented recordings).

Characters appear first in every voice list (Voiceover, Dialogue), so "Riya — warm Indian-English narrator" can be
used again and again, the way ElevenLabs' Voice Library and Suno's Voices/Personas work.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, fields
from pathlib import Path

GENDERS = ["female", "male", "neutral"]
AGES = ["Child", "Teen", "Young adult", "Adult", "Middle-aged", "Senior"]
COUNTRIES = ["India", "United States", "United Kingdom", "Australia", "Canada", "Ireland", "Scotland",
             "South Africa", "Nigeria", "Kenya", "UAE / Gulf", "Singapore", "Philippines", "France", "Germany",
             "Spain", "Mexico / Latin America", "Brazil", "Italy", "Japan", "Korea", "China", "Neutral / global"]
TONES = ["warm", "confident", "calm", "energetic", "authoritative", "friendly", "playful", "serious", "inspiring",
         "intimate", "dramatic", "news-reader", "storyteller"]


@dataclass
class Character:
    id: str
    name: str
    gender: str = "female"
    age: str = "Adult"
    country: str = "India"
    tone: str = "warm"
    lang: str = "en"
    voice: str = ""            # tts voice id that performs this character (st:…, my:…, hd:…, cb:…)
    style: str = ""            # default Voiceover style
    notes: str = ""
    created: str = ""
    sample: str = ""           # path of a short sample, once made

    @property
    def label(self) -> str:
        return f"{self.name} · {self.gender}, {self.age.lower()}, {self.country}"

    def describe(self) -> str:
        """A voice-design prompt for this character (Qwen3-TTS VoiceDesign / ElevenLabs-style description)."""
        acc = "" if self.country.startswith("Neutral") else f" with a natural {self.country} accent"
        return (f"A {self.age.lower()} {self.gender} voice{acc}; {self.tone} delivery, clear diction, studio "
                f"quality. {self.notes}".strip())


def root() -> Path:
    from .platform_info import user_data_dir

    d = user_data_dir() / "characters"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file() -> Path:
    return root() / "characters.json"


def all_characters() -> list[Character]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    names = {f.name for f in fields(Character)}
    return [Character(**{k: v for k, v in d.items() if k in names}) for d in data]


def save(ch: Character) -> Character:
    if not ch.id:
        ch.id = re.sub(r"[^a-z0-9]+", "-", ch.name.lower()).strip("-")[:30] + "-" + uuid.uuid4().hex[:4]
    if not ch.created:
        ch.created = time.strftime("%Y-%m-%d %H:%M")
    items = [c for c in all_characters() if c.id != ch.id] + [ch]
    _file().write_text(json.dumps([asdict(c) for c in items], indent=1, ensure_ascii=False), encoding="utf-8")
    return ch


def delete(cid: str):
    items = [c for c in all_characters() if c.id != cid]
    _file().write_text(json.dumps([asdict(c) for c in items], indent=1, ensure_ascii=False), encoding="utf-8")


def get(cid: str) -> Character | None:
    return next((c for c in all_characters() if c.id == cid), None)


def by_name(name: str) -> Character | None:
    n = name.strip().lower()
    return next((c for c in all_characters() if c.name.strip().lower() == n), None)


def suggest_voice(gender: str, lang: str = "en", exclude: set | None = None) -> str:
    """A voice for a new character: HD first if installed, then expressive, then studio — matching gender."""
    from .tts import voices_for

    exclude = exclude or set()
    try:
        vs = voices_for(lang)
    except Exception:  # noqa: BLE001
        vs = []
    pri = {"hd": 0, "cb": 1, "st": 2, "ko": 3}
    vs = sorted([v for v in vs if v.engine not in ("my", "el", "az") and v.id not in exclude],
                key=lambda v: (v.gender != gender, pri.get(v.engine, 5)))
    return vs[0].id if vs else ""


def resolve(voice: str) -> tuple[str, str]:
    """'char:<id>' → (tts voice id, style); anything else passes through."""
    if voice.startswith("char:"):
        ch = get(voice[5:])
        if ch:
            return ch.voice, ch.style
        return "", ""
    return voice, ""
