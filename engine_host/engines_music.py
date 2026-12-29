# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Music Studio engine — ACE-Step 1.5 (DiT + VAE + Qwen3 text encoder, optional 5 Hz planner LM).

Tasks: text2music (song from a description + lyrics), cover (restyle an existing track), repaint (regenerate
a time range), complete/extend, extract (stems), lego (add a part) — the last three need the base model.
Requests come from VERBATIM's Music Studio (verbatim/music_studio.py)."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def _handlers(req, cache, progress):
    import torch

    root = req["project_root"]                         # contains checkpoints/
    model = req.get("dit_model", "acestep-v15-turbo")
    lm = req.get("lm_model", "")
    key = ("acestep", root, model, lm)
    if key in cache:
        return cache[key]
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler

    if torch.cuda.is_available():
        dev = "cuda"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        dev = "mps"
    else:
        dev = "cpu"
    progress(0.05, "Loading the music model (first time takes a minute)…")
    dit = AceStepHandler()
    msg, ok = dit.initialize_service(project_root=root, config_path=model, device=dev,
                                     offload_to_cpu=bool(req.get("offload", dev == "cpu")))
    if not ok:
        raise RuntimeError(f"Music model failed to load: {msg}")
    llm = LLMHandler()
    if lm:
        backend = "mlx" if dev == "mps" and _has_mlx() else ("vllm" if dev == "cuda" and _has_vllm() else "pt")
        progress(0.12, "Loading the song planner…")
        msg, ok = llm.initialize(checkpoint_dir=os.path.join(root, "checkpoints"), lm_model_path=lm, backend=backend,
                                 device=dev)
        if not ok:
            llm = LLMHandler()   # carry on without the planner
    cache.clear()                # one music model in memory at a time
    cache[key] = (dit, llm)
    return cache[key]


def _has_mlx():
    try:
        import mlx.core  # noqa: F401

        return True
    except Exception:
        return False


def _has_vllm():
    try:
        import vllm  # noqa: F401

        return True
    except Exception:
        return False


FIELDS = ("task_type", "caption", "lyrics", "instrumental", "vocal_language", "bpm", "keyscale", "timesignature",
          "duration", "inference_steps", "seed", "guidance_scale", "use_adg", "shift", "infer_method",
          "reference_audio", "src_audio", "repainting_start", "repainting_end", "audio_cover_strength",
          "thinking", "lm_temperature", "lm_cfg_scale", "lm_top_p", "lm_negative_prompt", "use_cot_caption",
          "use_cot_metas", "use_cot_language", "instruction")


def generate(req: dict, progress, cache: dict) -> dict:
    from acestep.inference import GenerationConfig, GenerationParams, generate_music

    dit, llm = _handlers(req, cache, progress)
    _use_lora(dit, req.get("lora") or "", float(req.get("lora_scale", 1.0)), cache, progress)
    p = {k: req[k] for k in FIELDS if k in req and req[k] is not None}
    if not getattr(llm, "llm_initialized", False) and not getattr(llm, "initialized", False):
        p["thinking"] = False
        p.setdefault("use_cot_caption", False)
        p.setdefault("use_cot_metas", False)
        p.setdefault("use_cot_language", False)
    params = GenerationParams(**p)
    seeds = req.get("seeds")
    config = GenerationConfig(batch_size=int(req.get("batch_size", 1)), use_random_seed=not seeds,
                              seeds=seeds, audio_format=req.get("audio_format", "wav32"))
    out_dir = Path(req["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    progress(0.2, "Composing…")
    res = generate_music(dit, llm, params, config, save_dir=str(out_dir))
    if not res.success:
        raise RuntimeError(res.error or "music generation failed")
    tracks = []
    for a in res.audios:
        pr = a.get("params", {}) or {}
        tracks.append({"path": a.get("path"), "seed": pr.get("seed"), "bpm": pr.get("bpm") or pr.get("cot_bpm"),
                       "key": a.get("key") or pr.get("keyscale") or pr.get("cot_keyscale"),
                       "caption": pr.get("cot_caption") or pr.get("caption"), "duration": pr.get("duration")})
    return {"tracks": tracks, "elapsed": time.time() - t0}



# ---------------------------------------------------------------- 3.11 "My sound": your own LoRA
def _use_lora(dit, path: str, scale: float, cache: dict, progress):
    """Load (or swap, or drop) the user's trained sound on the music model."""
    cur = cache.get("_lora", "")
    if path == cur:
        if path and hasattr(dit, "set_lora_scale"):
            dit.set_lora_scale(scale)
        return
    if cur and hasattr(dit, "unload_lora"):
        dit.unload_lora()
        cache["_lora"] = ""
    if path:
        progress(0.15, "Loading your sound…")
        msg = dit.load_lora(path)
        if isinstance(msg, str) and msg.startswith("❌"):
            raise RuntimeError("Your sound could not be loaded: " + msg.lstrip("❌ "))
        if hasattr(dit, "set_lora_scale"):
            dit.set_lora_scale(scale)
        cache["_lora"] = path


def train(req: dict, progress, cache: dict) -> dict:
    """Train a LoRA on the user's own songs with ACE-Step's Side-Step trainer (preprocess + fixed training).
    req: project_root, dataset_json, work_dir, epochs, rank, model_variant, device."""
    import re
    import subprocess

    try:                                            # the trainer's console UI; added after 3.10 runtimes were built
        import rich  # noqa: F401
    except ImportError:
        import subprocess as _sp

        try:
            _sp.run([sys.executable, "-m", "pip", "install", "--quiet", "rich>=13"], check=False, timeout=300)
        except Exception:  # noqa: BLE001 — the trainer reports it if it really needs it
            pass
    cache.clear()                                   # free the generation model: training needs the memory
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass
    root = Path(req["project_root"])
    work = Path(req["work_dir"])
    tensors, out = work / "tensors", work / "lora"
    tensors.mkdir(parents=True, exist_ok=True)
    epochs = int(req.get("epochs", 60))
    common = ["--checkpoint-dir", str(root / "checkpoints"), "--model-variant", req.get("model_variant", "turbo"),
              "--dataset-dir", str(tensors), "--output-dir", str(out), "--device", req.get("device", "auto"),
              "--num-workers", "0"]
    if sys.platform == "darwin":
        common += ["--no-pin-memory"]
    pre = [sys.executable, str(root / "train.py"), "fixed", *common, "--preprocess",
           "--dataset-json", req["dataset_json"], "--tensor-output", str(tensors),
           "--max-duration", str(float(req.get("max_duration", 240)))]
    fit = [sys.executable, str(root / "train.py"), "fixed", *common, "--epochs", str(epochs),
           "--rank", str(int(req.get("rank", 32))), "--alpha", str(int(req.get("rank", 32)) * 2),
           "--save-every", str(max(5, epochs // 4)), "--warmup-steps", str(int(req.get("warmup", 50)))]
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTORCH_ENABLE_MPS_FALLBACK="1")
    ep_re = re.compile(r"Epoch (\d+)/(\d+)")
    t0 = time.time()

    def run(cmd, phase):
        proc = subprocess.Popen(cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env=env, bufsize=1)
        tail: list[str] = []
        t1 = time.time()
        for line in proc.stdout:
            line = line.rstrip()
            tail = (tail + [line])[-40:]
            m = ep_re.search(line) if phase == "train" else None
            if m:
                e, n = int(m.group(1)), int(m.group(2))
                eta = (time.time() - t1) / max(e, 1) * (n - e)
                progress(0.15 + 0.83 * e / max(n, 1),
                         f"Learning your sound — epoch {e} of {n} · about {int(eta // 60) + 1} min left")
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"{'Preparing the songs' if phase == 'pre' else 'Training'} stopped: "
                               + "\n".join(tail[-12:]))

    progress(0.02, "Preparing your songs (encoding audio and lyrics)…")
    run(pre, "pre")
    if not any(tensors.glob("*.pt")):
        raise RuntimeError("None of the songs could be prepared for training.")
    progress(0.15, "Learning your sound…")
    run(fit, "train")
    final = out / "final"
    if not final.exists():
        raise RuntimeError("Training finished but no sound was saved.")
    return {"lora": str(final), "elapsed": time.time() - t0}
