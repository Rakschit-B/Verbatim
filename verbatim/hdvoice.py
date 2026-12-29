# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""HD voices (3.8): the large expressive speech models, run on your own computer.

Why: the studio voices (Supertonic / Kokoro, ~100 M parameters) are fast but flat. The 2026 open models that
rival ElevenLabs are 1.7–5 B parameter language-model TTS. On Apple Silicon they run through MLX (mlx-audio);
on Windows / Intel the Qwen models run through PyTorch (slow on CPU — use Settings › Cloud GPU for long scripts).

Engines
* Fish Audio S2 Pro (Mac) — top open-weight model on the Speech Arena; 80+ languages; inline audio tags
  ([excited], [whisper], [sigh], [laughing] …) — the same idea as ElevenLabs v3's tags; clones from a reference.
  Fish Audio Research Licence: internal, non-commercial use.
* Qwen3-TTS 1.7 B (Apache-2.0) — CustomVoice: 9 premium voices + a plain-English acting note per line;
  VoiceDesign: describe a voice in words and it is created (like ElevenLabs Voice Design); Base: 3-second clone.
  10 languages (no Hindi — Hindi goes to Fish / Chatterbox).

Voice ids:  hd:q:<Speaker>   Qwen preset          hd:d:<slug>   a designed voice (saved reference)
            hd:my:<slug>     one of your consented Voice Lab voices, performed by the HD engine
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .platform_info import IS_APPLE_SILICON

QWEN_LANGS = {"en": "english", "zh": "chinese", "ja": "japanese", "ko": "korean", "de": "german", "fr": "french",
              "ru": "russian", "pt": "portuguese", "es": "spanish", "it": "italian"}
FISH_LANGS = set(QWEN_LANGS) | {"hi", "ar", "nl", "pl", "tr", "id", "vi", "th", "uk", "sv", "da", "fi", "no", "cs",
                                "el", "he", "hu", "ro", "bn", "ta", "te", "mr", "gu", "kn", "ml", "pa", "ur", "fa",
                                "ms", "bg", "hr", "sk", "sl", "et", "lv", "lt", "ca"}

ENGINES = {
    "fish": {"label": "Fish Audio S2 Pro", "mlx": "mlx-community/fish-audio-s2-pro", "torch": "", "gb": 11,
             "licence": "Fish Audio Research Licence (internal use)"},
    "qwen-custom": {"label": "Qwen3-TTS CustomVoice 1.7B", "mlx": "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-6bit",
                    "torch": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "gb": 2.5, "licence": "Apache-2.0"},
    "qwen-design": {"label": "Qwen3-TTS VoiceDesign 1.7B", "mlx": "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16",
                    "torch": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "gb": 4.3, "licence": "Apache-2.0"},
    "qwen-base": {"label": "Qwen3-TTS Base 1.7B (cloning)", "mlx": "", "torch": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
                  "gb": 4.3, "licence": "Apache-2.0"},
}

PRESETS = [  # Qwen3-TTS CustomVoice speakers (they speak every Qwen language)
    ("Ryan", "male", "bright, confident narrator"),
    ("Aiden", "male", "warm, relaxed storyteller"),
    ("Serena", "female", "gentle, intimate"),
    ("Vivian", "female", "crisp, assured"),
    ("Sohee", "female", "warm, emotional"),
    ("Ono_Anna", "female", "light, playful"),
    ("Uncle_Fu", "male", "deep, seasoned"),
    ("Dylan", "male", "youthful, easy"),
    ("Eric", "male", "lively, upbeat"),
]

# VERBATIM direction → Fish S2 Pro inline tag / Qwen acting note
TAGS = {"warm": "[warm tone]", "inspiring": "[hopeful]", "calm": "[calm]", "joyful": "[delight]",
        "excited": "[excited]", "serious": "[serious]", "sad": "[sad]", "urgent": "[urgent]", "whisper": "[whisper]"}
NOTES = {"neutral": "Natural, clear and well paced.",
         "warm": "Warm and friendly, with a gentle smile in the voice.",
         "inspiring": "Hopeful and uplifting, building gently.",
         "calm": "Calm, soft and reassuring.",
         "joyful": "Joyful and bright.",
         "excited": "Excited and energetic.",
         "serious": "Serious and measured.",
         "sad": "Sad and tender, slower.",
         "urgent": "Urgent and driving.",
         "whisper": "Whispered, close to the microphone."}


def backend() -> str:
    """'mlx' on Apple Silicon, else 'torch'."""
    return "mlx" if IS_APPLE_SILICON else "torch"


def engine_available(key: str) -> bool:
    return bool(ENGINES[key][backend()])


def model_dir(key: str) -> Path:
    from .platform_info import models_dir

    repo = ENGINES[key][backend()]
    return models_dir() / "hdvoice" / repo.split("/")[-1]


def model_ready(key: str) -> bool:
    d = model_dir(key) if engine_available(key) else None
    return bool(d and (d / "config.json").exists() and (d / ".complete").exists())


def ensure_model(key: str, progress=None) -> Path:
    from .download import hf_files

    if not engine_available(key):
        raise RuntimeError(f"{ENGINES[key]['label']} needs an Apple Silicon Mac (or a Cloud GPU).")
    d = model_dir(key)
    if not model_ready(key):
        hf_files(ENGINES[key][backend()], d, progress, exclude=r"(^|/)\.|\.md$|\.png$|\.jpg$")
        (d / ".complete").write_text(time.strftime("%Y-%m-%d"))
    return d


def ready() -> bool:
    """At least one HD engine is installed (and its runtime)."""
    from . import runtimes

    try:
        return runtimes.is_ready("hdvoice") and any(model_ready(k) for k in ENGINES if engine_available(k))
    except Exception:
        return False


def install(keys=("qwen-custom",), progress=None):
    """Runtime + chosen models. Big downloads; called from Voiceover › Get HD voices."""
    from . import runtimes

    say = progress or (lambda f, m: None)
    runtimes.ensure("hdvoice", lambda f, m: say(0.4 * f, m))
    keys = [k for k in keys if engine_available(k)]
    for i, k in enumerate(keys):
        ensure_model(k, lambda f, m, i=i: say(0.4 + 0.6 * (i + f) / len(keys), m))
    say(1.0, "HD voices ready")


# ------------------------------------------------------------------ designed voices

@dataclass
class Designed:
    slug: str
    name: str
    description: str
    gender: str = "female"
    lang: str = "en"
    ref_text: str = ""
    created: str = ""

    @property
    def folder(self) -> Path:
        from .platform_info import models_dir

        return models_dir() / "hdvoice" / "designed" / self.slug

    @property
    def ref_wav(self) -> Path:
        return self.folder / "reference.wav"


def designed() -> list[Designed]:
    from .platform_info import models_dir

    out = []
    for f in sorted((models_dir() / "hdvoice" / "designed").glob("*/voice.json")):
        try:
            d = Designed(**json.loads(f.read_text(encoding="utf-8")))
            if d.ref_wav.exists():
                out.append(d)
        except (OSError, ValueError, TypeError):
            pass
    return out


SAMPLE = {"en": "Every great story begins with a single voice. Let me tell you about the moment everything changed — "
                "quietly at first, and then all at once.",
          "hi": "हर बड़ी कहानी एक आवाज़ से शुरू होती है। मैं आपको उस पल के बारे में बताता हूँ जब सब कुछ बदल गया।"}


def design(name: str, description: str, lang: str = "en", gender: str = "female", progress=None) -> Designed:
    """Create a new voice from a written description (Qwen3-TTS VoiceDesign) and keep it as a reusable reference."""
    from . import runtimes

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"voice-{int(time.time())}"
    d = Designed(slug, name, description, gender, lang, SAMPLE.get(lang, SAMPLE["en"]),
                 time.strftime("%Y-%m-%d %H:%M"))
    d.folder.mkdir(parents=True, exist_ok=True)
    mdir = ensure_model("qwen-design", progress)
    host = runtimes.EngineHost.get("hdvoice", progress)
    host.request("hd_tts", progress, backend=backend(), engine="qwen-design", model=str(mdir), text=d.ref_text,
                 instruct=description, language=QWEN_LANGS.get(lang, "auto"), out=str(d.ref_wav))
    (d.folder / "voice.json").write_text(json.dumps(asdict(d), indent=2, ensure_ascii=False), encoding="utf-8")
    return d


# ------------------------------------------------------------------ the voice list + synthesis

def voices(lang: str) -> list:
    """tts.Voice entries for the HD engines that can speak `lang` (only when installed)."""
    from .tts import Voice

    if not ready():
        return []
    out = []
    if lang in FISH_LANGS and model_ready("fish") or (lang in QWEN_LANGS and model_ready("qwen-base")):
        for d in designed():
            out.append(Voice(f"hd:d:{d.slug}", f"{d.name} · HD", d.gender, d.description[:60], "hd", (lang,)))
        from . import voicelab

        for cv in voicelab.library():
            out.append(Voice(f"hd:my:{cv.id[3:]}", f"★ {cv.name} · HD", cv.gender, "your voice, HD engine", "hd",
                             (lang,)))
    if lang in QWEN_LANGS and model_ready("qwen-custom"):
        for spk, g, ch in PRESETS:
            out.append(Voice(f"hd:q:{spk}", f"{spk.replace('_', ' ')} · HD", g, ch, "hd", tuple(QWEN_LANGS)))
    return out


def _clone_engine(lang: str) -> str:
    if backend() == "mlx" and model_ready("fish") and lang in FISH_LANGS:
        return "fish"
    if model_ready("qwen-base") and lang in QWEN_LANGS:
        return "qwen-base"
    raise RuntimeError("No HD cloning engine is installed for this language.")


def speak(text: str, lang: str, vid: str, direction: dict | None = None, seed: int = 0) -> tuple[np.ndarray, int]:
    """One line → (mono float32, sample_rate)."""
    import tempfile

    from . import runtimes
    from .voicelab import read_wav

    d = direction or {}
    emo = d.get("emotion") or "neutral"
    kind, _, ident = vid[3:].partition(":")
    req: dict = {"backend": backend(), "language": QWEN_LANGS.get(lang, "auto"), "seed": seed}
    if kind == "q":
        note = NOTES.get(emo, NOTES["neutral"])
        if d.get("instruct"):                     # 3.11 delivery style: pace, pauses, melody as an acting note
            note = f"{d['instruct']} Emotion: {note}"
        req.update(engine="qwen-custom", model=str(ensure_model("qwen-custom")), speaker=ident, text=text,
                   instruct=note)
    else:
        if kind == "d":
            dv = next((x for x in designed() if x.slug == ident), None)
            if not dv:
                raise RuntimeError(f"The designed voice “{ident}” is missing.")
            ref, ref_text = dv.ref_wav, dv.ref_text
        else:
            from . import voicelab

            cv = voicelab.get("my:" + ident)
            if not cv:
                raise RuntimeError("That Voice Lab voice is missing.")
            if not (cv.consent_id or cv.rights):
                raise RuntimeError(f"“{cv.name}” has no consent record — add one in Voice Lab first.")
            ref, ref_text = cv.ref_wav, cv.ref_text
        eng = _clone_engine(lang)
        tag = TAGS.get(emo, "") if eng == "fish" else ""
        if eng == "fish" and d.get("style_tag"):  # 3.11 delivery style as a Fish S2 inline direction
            tag = (d["style_tag"] + (" " + tag if tag else "")).strip()
        req.update(engine=eng, model=str(ensure_model(eng)), ref_audio=str(ref), ref_text=ref_text,
                   text=(f"{tag} {text}" if tag else text))
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "line.wav"
        host = runtimes.EngineHost.get("hdvoice")
        host.request("hd_tts", None, out=str(out), **req)
        a, sr = read_wav(out)
    if a.ndim > 1:
        a = a.mean(1)
    return a.astype(np.float32), sr
