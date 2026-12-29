# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Personal voice models (3.12) — GPT-SoVITS v2 few-shot fine-tuning (RVC-Boss, MIT).

Zero-shot cloning copies a voice from 10–30 s. Fine-tuning learns it from 1–10 minutes: closer timbre, the
person's own rhythm and pronunciation. GPT-SoVITS speaks English, Chinese, Japanese, Korean and Cantonese.

train(req):  {root (GPT-SoVITS source), list_file ("wav|speaker|lang|text" lines), wav_dir, exp_name, exp_root,
              s2_epochs, s1_epochs, batch}
  1-get-text → 2-get-hubert-wav32k → 3-get-semantic → s2_train (SoVITS) → s1_train (GPT), exactly as the
  GPT-SoVITS WebUI runs them (same scripts, same environment variables), then returns the two weight files.
speak(req):  {root, gpt, sovits, ref_audio, ref_text, ref_lang, aux_refs, text, lang, speed, seed, out}
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

LANG = {"en": "en", "zh": "zh", "ja": "ja", "ko": "ko", "yue": "yue"}
PRE = "GPT_SoVITS/pretrained_models"
P = {"bert": f"{PRE}/chinese-roberta-wwm-ext-large", "hubert": f"{PRE}/chinese-hubert-base",
     "s2G": f"{PRE}/gsv-v2final-pretrained/s2G2333k.pth", "s2D": f"{PRE}/gsv-v2final-pretrained/s2D2333k.pth",
     "s1": f"{PRE}/gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt"}
_TTS: dict = {}


def shims():
    """jieba_fast needs a C compiler to install; the pure-Python jieba gives the same results (a bit slower)."""
    try:
        import jieba_fast  # noqa: F401
        return
    except ImportError:
        pass
    import site

    sp = Path(site.getsitepackages()[0])
    d = sp / "jieba_fast"
    d.mkdir(exist_ok=True)
    (d / "__init__.py").write_text("from jieba import *  # noqa\nfrom jieba import lcut, cut, load_userdict  # noqa\n")
    (d / "posseg.py").write_text("from jieba.posseg import *  # noqa\n")


def _cuda() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except Exception:  # noqa: BLE001
        return False


def _run(root: Path, script: str, env: dict, progress, frac: float, label: str, args=()):
    progress(frac, label)
    e = dict(os.environ, **{k: str(v) for k, v in env.items()}, PYTHONUNBUFFERED="1")
    e["PYTHONPATH"] = os.pathsep.join([str(root), str(root / "GPT_SoVITS"), e.get("PYTHONPATH", "")])
    p = subprocess.Popen([sys.executable, "-s", script, *args], cwd=str(root), env=e, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    tail: list[str] = []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-30:]
        m = re.search(r"[Ee]poch[ :=]+(\d+)", line)
        if m and label.startswith("Learning"):
            progress(frac, f"{label} — epoch {m.group(1)}")
    p.wait()
    if p.returncode != 0:
        raise RuntimeError(f"{label} stopped:\n" + "\n".join(tail[-12:]))


def train(req: dict, progress) -> dict:
    shims()
    root = Path(req["root"])
    exp, exp_root = req["exp_name"], Path(req["exp_root"])
    opt = exp_root / exp
    opt.mkdir(parents=True, exist_ok=True)
    half = _cuda()
    base = {"inp_text": req["list_file"], "inp_wav_dir": req["wav_dir"], "exp_name": exp, "opt_dir": str(opt),
            "i_part": "0", "all_parts": "1", "_CUDA_VISIBLE_DEVICES": "0", "is_half": str(half), "version": "v2"}
    t0 = time.time()
    _run(root, "GPT_SoVITS/prepare_datasets/1-get-text.py", {**base, "bert_pretrained_dir": str(root / P["bert"])},
         progress, 0.03, "Reading the transcripts")
    parts = opt / "2-name2text-0.txt"
    if parts.exists():
        lines = parts.read_text(encoding="utf8").strip("\n")
        (opt / "2-name2text.txt").write_text(lines + "\n", encoding="utf8")
        parts.unlink()
    if not (opt / "2-name2text.txt").read_text(encoding="utf8").strip():
        raise RuntimeError("No usable lines in the training list (check the transcripts and the language).")
    _run(root, "GPT_SoVITS/prepare_datasets/2-get-hubert-wav32k.py",
         {**base, "cnhubert_base_dir": str(root / P["hubert"])}, progress, 0.10, "Listening to the voice")
    _run(root, "GPT_SoVITS/prepare_datasets/3-get-semantic.py",
         {**base, "pretrained_s2G": str(root / P["s2G"]), "s2config_path": "GPT_SoVITS/configs/s2.json"},
         progress, 0.18, "Encoding the voice")
    sem = opt / "6-name2semantic-0.tsv"
    rows = ["item_name\tsemantic_audio"] + (sem.read_text(encoding="utf8").strip("\n").split("\n")
                                             if sem.exists() else [])
    (opt / "6-name2semantic.tsv").write_text("\n".join(rows) + "\n", encoding="utf8")
    if sem.exists():
        sem.unlink()
    tmp = root / "TEMP"
    tmp.mkdir(exist_ok=True)
    batch = int(req.get("batch", 4 if half else 2))
    # ---- SoVITS (timbre)
    cfg = json.loads((root / "GPT_SoVITS/configs/s2.json").read_text())
    cfg["train"].update(batch_size=batch, epochs=int(req.get("s2_epochs", 8)), text_low_lr_rate=0.4,
                        pretrained_s2G=str(root / P["s2G"]), pretrained_s2D=str(root / P["s2D"]),
                        if_save_latest=True, if_save_every_weights=True,
                        save_every_epoch=int(req.get("s2_epochs", 8)), gpu_numbers="0", grad_ckpt=False,
                        lora_rank=32)
    if not half:
        cfg["train"]["fp16_run"] = False
    cfg["model"]["version"] = "v2"
    cfg["data"]["exp_dir"] = cfg["s2_ckpt_dir"] = str(opt)
    sov_dir = Path(req.get("weights_dir", opt / "weights"))
    sov_dir.mkdir(parents=True, exist_ok=True)
    cfg["save_weight_dir"] = str(sov_dir)
    cfg["name"] = exp
    cfg["version"] = "v2"
    (opt / "logs_s2_v2").mkdir(exist_ok=True)
    s2cfg = tmp / f"tmp_s2_{exp}.json"
    s2cfg.write_text(json.dumps(cfg))
    _run(root, "GPT_SoVITS/s2_train.py", {"version": "v2"}, progress, 0.25, "Learning the timbre (SoVITS)",
         ["--config", str(s2cfg)])
    # ---- GPT (rhythm, pronunciation)
    import yaml

    s1 = yaml.safe_load((root / "GPT_SoVITS/configs/s1longer-v2.yaml").read_text())
    s1["train"].update(batch_size=batch, epochs=int(req.get("s1_epochs", 15)),
                       save_every_n_epoch=int(req.get("s1_epochs", 15)), if_save_every_weights=True,
                       if_save_latest=True, if_dpo=False, half_weights_save_dir=str(sov_dir), exp_name=exp)
    if not half:
        s1["train"]["precision"] = "32"
    s1["pretrained_s1"] = str(root / P["s1"])
    s1["train_semantic_path"] = str(opt / "6-name2semantic.tsv")
    s1["train_phoneme_path"] = str(opt / "2-name2text.txt")
    s1["output_dir"] = str(opt / "logs_s1_v2")
    s1cfg = tmp / f"tmp_s1_{exp}.yaml"
    s1cfg.write_text(yaml.dump(s1, default_flow_style=False))
    _run(root, "GPT_SoVITS/s1_train.py", {"version": "v2", "hz": "25hz", "_CUDA_VISIBLE_DEVICES": "0"}, progress,
         0.65, "Learning the rhythm and pronunciation (GPT)", ["--config_file", str(s1cfg)])
    sov = sorted(glob.glob(str(sov_dir / f"{exp}_e*.pth")), key=os.path.getmtime)
    gpt = sorted(glob.glob(str(sov_dir / f"{exp}-e*.ckpt")), key=os.path.getmtime)
    if not sov or not gpt:
        raise RuntimeError("Training finished but the voice model files were not found.")
    progress(1.0, "Personal voice model ready")
    return {"sovits": sov[-1], "gpt": gpt[-1], "elapsed": time.time() - t0}


def _pipeline(root: Path, gpt: str, sovits: str):
    key = (str(root), gpt, sovits)
    if key in _TTS:
        return _TTS[key]
    shims()
    os.chdir(root)
    for p in (str(root), str(root / "GPT_SoVITS")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from TTS_infer_pack.TTS import TTS, TTS_Config  # noqa: PLC0415

    dev = "cuda" if _cuda() else "cpu"
    cfg = TTS_Config({"custom": {"device": dev, "is_half": dev == "cuda", "version": "v2",
                                 "t2s_weights_path": gpt, "vits_weights_path": sovits,
                                 "bert_base_path": str(root / P["bert"]), "cnhuhbert_base_path": str(root / P["hubert"])}})
    _TTS.clear()
    _TTS[key] = TTS(cfg)
    return _TTS[key]


def speak(req: dict, progress) -> dict:
    import numpy as np
    import soundfile as sf

    t0 = time.time()
    progress(0.1, "Performing the line (personal voice model)…")
    tts = _pipeline(Path(req["root"]), req["gpt"], req["sovits"])
    lang = LANG.get(req.get("lang", "en"), "en")
    inp = {"text": req["text"], "text_lang": lang, "ref_audio_path": req["ref_audio"],
           "aux_ref_audio_paths": req.get("aux_refs") or [], "prompt_text": req.get("ref_text", ""),
           "prompt_lang": LANG.get(req.get("ref_lang", lang), lang), "top_k": 15, "top_p": 1.0,
           "temperature": float(req.get("temperature", 1.0)), "text_split_method": "cut5", "batch_size": 1,
           "speed_factor": float(req.get("speed", 1.0)), "fragment_interval": 0.3,
           "seed": int(req.get("seed") or -1), "parallel_infer": True, "repetition_penalty": 1.35}
    parts, sr = [], 32000
    for sr, chunk in tts.run(inp):
        parts.append(np.asarray(chunk, dtype=np.float32).reshape(-1))
    a = np.concatenate(parts) if parts else np.zeros(0, np.float32)
    if a.dtype != np.float32 or np.abs(a).max() > 1.5:
        a = a.astype(np.float32) / 32768.0
    sf.write(req["out"], a, int(sr), subtype="PCM_16")
    return {"out": req["out"], "sr": int(sr), "seconds": len(a) / sr, "elapsed": time.time() - t0}
