# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Fish Audio server (3.12) — Drama 3 / S2-Pro on an NVIDIA machine (office PC or Cloud GPU).

Fish Audio Drama 3 is the strongest open expressive model (multi-character scenes, strong emotion, long
takes) but runs on NVIDIA GPUs only. Start the official server there:

    python tools/api_server.py --listen 0.0.0.0:8080 --llama-checkpoint-path checkpoints/drama-3 \\
        --device cuda:0 --api-key <a long random key>

and enter its address and key in VERBATIM › Settings › Fish Audio server. VERBATIM then
* clones learned voices with it (their samples are sent as references, with transcripts),
* voices whole dialogue scenes in one pass — every character in one performance (<|speaker:N|> tags),
* keeps inline tags such as [whisper], [laughing], [angry] (performed, not read).

Licence — read before client work: Drama 3 and the code are under the Fish Audio Community License: commercial
use is allowed only while the annual revenue of Infinite Story and its affiliates is under USD 500,000; above
that a separate licence from Fish Audio is needed. S2-Pro weights are under the Fish Audio Research License
(research / non-commercial only). Delivering finished audio to clients is allowed under the Community terms;
giving clients self-serve access is not.
"""
from __future__ import annotations

import base64
import io

import numpy as np

KEYRING = ("VERBATIM", "fish-server-key")


def settings() -> dict:
    from .settings import Settings

    s = Settings.load()
    return {"url": (getattr(s, "fish_server_url", "") or "").rstrip("/")}


def set_server(url: str, key: str = ""):
    from .settings import Settings

    s = Settings.load()
    s.fish_server_url = url.strip().rstrip("/")
    s.save()
    if key:
        try:
            import keyring

            keyring.set_password(*KEYRING, key.strip())
        except Exception:  # noqa: BLE001
            pass


def _key() -> str:
    try:
        import keyring

        return keyring.get_password(*KEYRING) or ""
    except Exception:  # noqa: BLE001
        return ""


def configured() -> bool:
    return bool(settings()["url"])


_HEALTH: dict = {}


def healthy(timeout: float = 4.0) -> bool:
    import time

    import requests

    url = settings()["url"]
    if not url:
        return False
    hit = _HEALTH.get(url)
    if hit and time.time() - hit[1] < 60:
        return hit[0]
    try:
        ok = requests.get(url + "/v1/health", timeout=timeout).json().get("status") == "ok"
    except Exception:  # noqa: BLE001
        ok = False
    _HEALTH[url] = (ok, time.time())
    return ok


def _ref(path, text: str, speaker: int | None = None) -> dict:
    from pathlib import Path

    r = {"audio": base64.b64encode(Path(path).read_bytes()).decode(), "text": text or ""}
    if speaker is not None:
        r["speaker"] = int(speaker)
    return r


def tts(text: str, refs: list[dict], seed: int = 0, temperature: float | None = None,
        single_chunk: bool = False, timeout: int = 600) -> tuple[np.ndarray, int]:
    import requests
    import soundfile as sf

    url = settings()["url"]
    if not url:
        raise RuntimeError("No Fish Audio server is set (Settings › Fish Audio server).")
    body = {"text": text, "references": refs, "format": "wav", "normalize": True, "chunk_length": 200}
    if seed:
        body["seed"] = int(seed)
    if temperature:
        body["temperature"] = float(temperature)
    if single_chunk:
        body["single_chunk"] = True
    h = {"content-type": "application/json"}
    if _key():
        h["authorization"] = f"Bearer {_key()}"
    r = requests.post(url + "/v1/tts", json=body, headers=h, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Fish Audio server: {r.status_code} {r.text[:200]}")
    a, sr = sf.read(io.BytesIO(r.content), dtype="float32")
    return (a.mean(1) if a.ndim > 1 else a), int(sr)


def voice_refs(cv, speaker: int | None = None, max_refs: int = 3) -> list[dict]:
    """A learned voice's best samples as references (10–30 s in total is what Fish recommends)."""
    use = [s for s in cv.samples if s.get("use", True)] or cv.samples
    use = sorted(use, key=lambda s: -int(s.get("quality", 0)))[:max_refs]
    if not use:
        return [_ref(cv.ref_wav, cv.ref_text, speaker)]
    return [_ref(cv.folder / s["file"], s.get("text", ""), speaker) for s in use]


def scene(lines: list[tuple[str, str]], refs_for) -> tuple[np.ndarray, int]:
    """[(voice_id, text), …] → one performance with every character (Drama 3 speaker tags).
    refs_for(voice_id, speaker_index) → list of references for that voice."""
    order: list[str] = []
    for vid, _t in lines:
        if vid not in order:
            order.append(vid)
    if len(order) > 16:
        raise ValueError("A scene can have up to 16 characters.")
    refs = []
    for i, vid in enumerate(order):
        refs += refs_for(vid, i)
    text = " ".join(f"<|speaker:{order.index(v)}|>{t.strip()}" for v, t in lines)
    return tts(text, refs, single_chunk=len(text.encode()) < 1200)
