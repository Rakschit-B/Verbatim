# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Personal voice models (3.12): train a learned voice on 1–10 minutes of its recordings (GPT-SoVITS v2).

From a consented Voice Lab voice:
1. its recordings are cleaned (music removed when present), cut at pauses into 3–12 s clips and written down
   with VERBATIM's own transcriber (you can correct the list);
2. GPT-SoVITS learns the timbre (SoVITS) and the rhythm/pronunciation (GPT);
3. the voice then speaks through its own model — "hd:my:<voice>" uses it automatically when its engine is set
   to "Personal model".

Languages: English, Chinese, Japanese, Korean, Cantonese (no Hindi — use VoxCPM2 for Hindi).
Time: about 10–25 minutes with an NVIDIA GPU; on a Mac the trainer runs on the CPU (the GPT-SoVITS authors found
Mac-GPU training lowers quality) — roughly an hour or two for 3–5 minutes of audio.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

HF_REPO = "lj1995/GPT-SoVITS"
NEEDED = ["chinese-roberta-wwm-ext-large/", "chinese-hubert-base/", "gsv-v2final-pretrained/"]
LANGS = {"en", "zh", "ja", "ko", "yue"}
CLIP_SR = 32000


def available(lang: str) -> bool:
    return lang in LANGS


def pretrained_ready() -> bool:
    from . import runtimes

    src = runtimes.source_dir("sovits")
    return bool(src and (src / "GPT_SoVITS/pretrained_models/.complete").exists())


def ensure_pretrained(progress=None):
    """Runtime + source + the v2 base models (≈1.3 GB from Hugging Face, once)."""
    from . import runtimes
    from .download import hf_files

    say = progress or (lambda f, m: None)
    runtimes.ensure("sovits", lambda f, m: say(0.5 * f, m))
    src = runtimes.source_dir("sovits")
    dest = src / "GPT_SoVITS/pretrained_models"
    if not (dest / ".complete").exists():
        hf_files(HF_REPO, dest, lambda f, m: say(0.5 + 0.5 * f, m),
                 include=r"^(chinese-roberta-wwm-ext-large|chinese-hubert-base|gsv-v2final-pretrained)/")
        (dest / ".complete").write_text(time.strftime("%Y-%m-%d"))
    return src


def model_dir(cv) -> Path:
    return cv.folder / "personal_model"


def info(cv) -> dict:
    try:
        return json.loads((model_dir(cv) / "model.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ready(cv) -> bool:
    i = info(cv)
    return bool(i.get("gpt") and Path(i["gpt"]).exists() and Path(i.get("sovits", "")).exists())


# ------------------------------------------------------------------ dataset
def build_dataset(cv, recordings: list[str] | None = None, progress=None, min_s: float = 3.0,
                  max_s: float = 12.0) -> dict:
    """Clips + "wav|speaker|lang|text" list. Uses the voice's full recordings when present, else its samples."""
    from .voicelab import decode, music_likely, resample, separate, speech_spans, transcribe_clip, write_wav
    from .voicequality import preprocess_reference

    say = progress or (lambda f, m: None)
    d = model_dir(cv) / "dataset"
    wav_dir = d / "wavs"
    wav_dir.mkdir(parents=True, exist_ok=True)
    srcs = list(recordings or [])
    if not srcs:
        full = cv.folder / "full_voice.wav"
        srcs = [str(full)] if full.exists() else [str(cv.folder / s["file"]) for s in cv.samples]
        srcs += [str(cv.folder / x) for x in (cv.extra_refs or []) if (cv.folder / x).exists()]
    rows, total = [], 0.0
    n = 0
    for i, p in enumerate(srcs):
        say(0.05 + 0.85 * i / max(1, len(srcs)), f"Cutting recording {i + 1} of {len(srcs)} into clips…")
        st = decode(p, 44100, 2)
        mono = st.mean(1)
        if music_likely(mono, 44100):
            v, _ = separate(st, 44100)
            mono = v.mean(1)
        spans = speech_spans(mono, 44100, min_gap=0.3)
        cur = None
        for a, b in spans + [(1e9, 1e9)]:
            if cur and (b - cur[0] > max_s or a >= 1e9):
                s0, e0 = cur
                if e0 - s0 >= min_s:
                    clip = preprocess_reference(mono[int(s0 * 44100):int(min(e0 + 0.1, len(mono) / 44100) * 44100)],
                                                44100)
                    clip = resample(clip, 44100, CLIP_SR)
                    n += 1
                    name = f"clip-{n:04d}.wav"
                    write_wav(wav_dir / name, clip, CLIP_SR)
                    try:
                        text = transcribe_clip(resample(clip, CLIP_SR, 16000), cv.lang)
                    except Exception:  # noqa: BLE001
                        text = ""
                    if text.strip():
                        rows.append({"file": name, "text": text.strip(), "seconds": round(len(clip) / CLIP_SR, 1)})
                        total += len(clip) / CLIP_SR
                cur = None
            if a < 1e9:
                cur = (cur[0], b) if cur else (a, b)
    meta = {"rows": rows, "seconds": round(total, 1), "lang": cv.lang, "built": time.strftime("%Y-%m-%d %H:%M")}
    (d / "dataset.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    say(1.0, f"{len(rows)} clips, {total / 60:.1f} minutes")
    return meta


def dataset(cv) -> dict:
    try:
        return json.loads((model_dir(cv) / "dataset" / "dataset.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"rows": [], "seconds": 0}


def check_rows(rows: list[dict]) -> list[str]:
    """Flag clips whose speaking rate is far from the rest — almost always a wrong or partial transcript
    (the dataset check from Coqui TTS's analysis notebooks, MPL-2.0 — reimplemented). Returns a note per row."""
    rates = [len(r.get("text", "")) / max(0.5, float(r.get("seconds", 0) or 0)) for r in rows]
    if len(rates) < 4:
        return [""] * len(rows)
    med = float(np.median(rates))
    mad = float(np.median(np.abs(np.array(rates) - med))) or 1.0
    notes = []
    for r, x in zip(rows, rates):
        z = (x - med) / (1.4826 * mad)
        notes.append("too few words for the audio — check" if z < -3 else
                     "too many words for the audio — check" if z > 3 else "")
    return notes


def save_dataset(cv, meta: dict):
    meta["seconds"] = round(sum(r.get("seconds", 0) for r in meta["rows"]), 1)
    (model_dir(cv) / "dataset" / "dataset.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                                            encoding="utf-8")


def list_file(cv) -> Path:
    meta = dataset(cv)
    lang = {"yue": "yue"}.get(cv.lang, cv.lang if cv.lang in LANGS else "en")
    p = model_dir(cv) / "dataset" / "train.list"
    p.write_text("\n".join(f"{r['file']}|{cv.slug}|{lang}|{r['text'].replace('|', ' ')}" for r in meta["rows"]
                           if r.get("text", "").strip()) + "\n", encoding="utf-8")
    return p


# ------------------------------------------------------------------ training + speaking
def train(cv, progress=None, s2_epochs: int = 8, s1_epochs: int = 15) -> dict:
    from .runtimes import EngineHost

    if not (cv.consent_id or cv.rights):
        raise PermissionError(f"“{cv.name}” has no consent record.")
    if not available(cv.lang):
        raise ValueError("Personal models speak English, Chinese, Japanese, Korean and Cantonese. For Hindi use "
                         "VoxCPM2.")
    say = progress or (lambda f, m: None)
    meta = dataset(cv)
    if meta.get("seconds", 0) < 45:
        raise ValueError(f"Only {meta.get('seconds', 0):.0f} s of transcribed speech — add recordings (1 minute is "
                         "the minimum, 3–10 minutes is best).")
    src = ensure_pretrained(lambda f, m: say(0.15 * f, m))
    host = EngineHost.get("sovits", say)
    exp = f"vbtm-{cv.slug}"[:40]
    res = host.request("sovits_train", lambda f, m: say(0.15 + 0.85 * f, m), root=str(src),
                       list_file=str(list_file(cv)), wav_dir=str(model_dir(cv) / "dataset" / "wavs"), exp_name=exp,
                       exp_root=str(model_dir(cv) / "exp"), weights_dir=str(model_dir(cv) / "weights"),
                       s2_epochs=int(s2_epochs), s1_epochs=int(s1_epochs))
    out = {"gpt": res["gpt"], "sovits": res["sovits"], "trained": time.strftime("%Y-%m-%d %H:%M"),
           "seconds": meta["seconds"], "minutes_taken": round(res.get("elapsed", 0) / 60, 1)}
    (model_dir(cv) / "model.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def speak(cv, text: str, lang: str, speed: float = 1.0, seed: int = 0) -> tuple[np.ndarray, int]:
    import tempfile

    from .runtimes import EngineHost, source_dir
    from .voicelab import read_wav

    i = info(cv)
    if not ready(cv):
        raise RuntimeError(f"“{cv.name}” has no personal model yet.")
    aux = [str(cv.folder / s["file"]) for s in cv.samples[1:4] if s.get("use", True)]
    first = cv.samples[0] if cv.samples else {"file": "reference.wav", "text": cv.ref_text}
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "line.wav"
        EngineHost.get("sovits").request("sovits_tts", None, root=str(source_dir("sovits")), gpt=i["gpt"],
                                         sovits=i["sovits"], ref_audio=str(cv.folder / first["file"]),
                                         ref_text=first.get("text", ""), ref_lang=cv.lang, aux_refs=aux, text=text,
                                         lang=lang, speed=speed, seed=seed, out=str(out))
        a, sr = read_wav(out)
    return (a.mean(1) if a.ndim > 1 else a).astype(np.float32), sr
