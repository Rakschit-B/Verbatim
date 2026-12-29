# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""VoxCPM2 engine (3.12) — OpenBMB, Apache-2.0. 48 kHz, 30 languages (Hindi included).

* clone:  reference_wav_path (+ prompt_wav_path/prompt_text for continuation — closer voice match)
* design: no reference; a description in parentheses before the text, "(warm, mature male narrator)Hello…"
* style:  the same parenthesised control works with a clone, so delivery notes steer the read.
Request: {model, text, ref_audio?, ref_text?, control?, steps?, cfg?, seed?, out}
"""
from __future__ import annotations

import time

_M: dict = {}


def _model(path: str):
    if path not in _M:
        import torch
        from voxcpm import VoxCPM

        _M.clear()
        kw = {}
        if torch.backends.mps.is_available():
            kw["device"] = "mps"
        try:
            _M[path] = VoxCPM.from_pretrained(path, load_denoiser=False, optimize=False, **kw)
        except TypeError:                                    # older voxcpm: no device argument
            _M[path] = VoxCPM.from_pretrained(path, load_denoiser=False, optimize=False)
    return _M[path]


def speak(req: dict, progress) -> dict:
    import numpy as np
    import soundfile as sf

    t0 = time.time()
    progress(0.1, "Performing the line (VoxCPM2)…")
    m = _model(req["model"])
    if req.get("seed"):
        import torch

        torch.manual_seed(int(req["seed"]))
    text = req["text"]
    control = (req.get("control") or "").strip().strip("()")
    ref = req.get("ref_audio") or None
    rtext = req.get("ref_text") or None
    kw = {"text": f"({control}){text}" if control else text,
          "cfg_value": float(req.get("cfg", 2.0)),
          "inference_timesteps": int(min(64, max(1, req.get("steps", 10)))),
          "max_len": int(min(4096, max(256, len(text) * 6))),
          "retry_badcase": False, "retry_badcase_max_times": 1}
    if ref:
        kw["reference_wav_path"] = ref
        if rtext:                                            # continuation mode: the best voice match
            kw["prompt_wav_path"], kw["prompt_text"] = ref, rtext
    wav = m.generate(**kw)
    a = np.asarray(wav, dtype=np.float32).reshape(-1)
    sr = 48000
    for owner in (m, getattr(m, "tts_model", None)):
        v = getattr(owner, "sample_rate", None)
        if isinstance(v, int) and v > 0:
            sr = v
            break
    pk = float(np.abs(a).max() or 1.0)
    if pk > 0.99:
        a = a / pk * 0.98
    sf.write(req["out"], a, sr, subtype="PCM_16")
    return {"out": req["out"], "sr": sr, "seconds": len(a) / sr, "elapsed": time.time() - t0}
