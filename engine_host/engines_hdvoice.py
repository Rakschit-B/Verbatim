# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""HD voices engine (3.8) — Fish Audio S2 Pro and Qwen3-TTS.

Apple Silicon: mlx-audio (MLX, Metal GPU). Windows / Intel / Linux: qwen-tts (PyTorch; CUDA when present).
Requests come from verbatim/hdvoice.py: {engine, model (local folder), text, language, speaker?, instruct?,
ref_audio?, ref_text?, seed?, out}."""
from __future__ import annotations

import time

_MODELS: dict = {}
_PROMPTS: dict = {}


def _write(path, audio, sr):
    import numpy as np
    import soundfile as sf

    a = np.asarray(audio, dtype=np.float32).reshape(-1)
    peak = float(np.abs(a).max() or 1.0)
    if peak > 0.99:
        a = a / peak * 0.98
    sf.write(path, a, int(sr), subtype="PCM_16")


def _mlx(req: dict):
    import mlx.core as mx
    import numpy as np
    from mlx_audio.tts.utils import load_model

    key = req["model"]
    if key not in _MODELS:
        _MODELS.clear()                       # one big model in memory at a time
        _PROMPTS.clear()
        _MODELS[key] = load_model(key)
    model = _MODELS[key]
    if req.get("seed"):
        mx.random.seed(int(req["seed"]))
    eng = req["engine"]
    if eng == "qwen-custom":
        it = model.generate_custom_voice(text=req["text"], speaker=req["speaker"], language=req.get("language", "auto"),
                                         instruct=req.get("instruct") or None)
    elif eng == "qwen-design":
        it = model.generate_voice_design(text=req["text"], instruct=req["instruct"], language=req.get("language", "auto"))
    elif eng == "fish":
        pk = (key, req["ref_audio"])
        if pk not in _PROMPTS:
            from mlx_audio.utils import load_audio

            ref = load_audio(req["ref_audio"], sample_rate=model.sample_rate)
            _PROMPTS[pk] = model.prepare_reference_prompt(ref, req.get("ref_text") or "")
        it = model.generate(text=req["text"], reference_prompt=_PROMPTS[pk], temperature=float(req.get("temperature", 0.7)),
                            verbose=False)
    else:
        raise ValueError(f"unknown HD engine {eng}")
    parts = [np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in it if getattr(r, "audio", None) is not None]
    if not parts:
        raise RuntimeError("The HD engine returned no audio")
    return np.concatenate(parts), int(getattr(model, "sample_rate", 24000))


def _torch(req: dict):
    import numpy as np
    import torch
    from qwen_tts import Qwen3TTSModel

    key = req["model"]
    if key not in _MODELS:
        _MODELS.clear()
        dev = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if dev.startswith("cuda") else torch.float32
        _MODELS[key] = Qwen3TTSModel.from_pretrained(key, device_map=dev, dtype=dtype)
    model = _MODELS[key]
    if req.get("seed"):
        torch.manual_seed(int(req["seed"]))
    eng = req["engine"]
    lang = req.get("language", "auto")
    lang = None if lang == "auto" else lang.capitalize()
    if eng == "qwen-custom":
        wavs, sr = model.generate_custom_voice(text=req["text"], speaker=req["speaker"], language=lang,
                                               instruct=req.get("instruct") or None)
    elif eng == "qwen-design":
        wavs, sr = model.generate_voice_design(text=req["text"], instruct=req["instruct"], language=lang)
    elif eng == "qwen-base":
        wavs, sr = model.generate_voice_clone(text=req["text"], language=lang, ref_audio=req["ref_audio"],
                                              ref_text=req.get("ref_text") or None)
    else:
        raise ValueError(f"{eng} needs an Apple Silicon Mac")
    return np.asarray(wavs[0], dtype=np.float32), int(sr)


def speak(req: dict, progress) -> dict:
    t0 = time.time()
    progress(0.1, "Performing the line…")
    audio, sr = (_mlx if req.get("backend") == "mlx" else _torch)(req)
    _write(req["out"], audio, sr)
    return {"out": req["out"], "sr": sr, "seconds": len(audio) / sr, "elapsed": time.time() - t0}
