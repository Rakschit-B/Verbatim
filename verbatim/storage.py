# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Library & storage (3.12): see everything VERBATIM keeps, and delete what you no longer need.

Scanned (nothing is ever deleted by scanning):
* Your work, in the output folder — voiceovers, songs, extracted audio, live calls, feature films, transcript
  projects, Voice Studio scripts, diagnostics. One row per project/run folder.
* Your library — learned voices, designed voices, trained sounds, Learning-library references.
* Caches — re-take caches inside voiceovers, temporary files.
* Downloaded engines and models — big; safe to delete (downloaded again when needed).

Deleting moves items to the Trash / Recycle Bin by default (recoverable). Library entries are removed through
their own module so lists stay consistent (a deleted voice disappears from every voice picker).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

OUTPUT_KINDS = {
    "Voiceovers": "Voiceover", "Music Studio": "Music", "Extracted Audio": "Extracted audio",
    "Live Calls": "Live call", "Feature Film": "Feature film", "Voice Studio": "Voice Studio",
    "Voice Studio scripts": "Script", "VERBATIM diagnostics": "Diagnostics", "Video Maker": "Video",
}
SKIP_TOP = {".verbatim", "MASTER_TRANSCRIPTION_LOG.xlsx"}
GROUPS = ["Work", "Library", "Cache", "Engines & models"]
INDEX_SUFFIXES = {".json", ".xlsx", ".sqlite", ".db", ".lock", ".tmp"}


@dataclass
class Item:
    id: str                    # unique key (path or registry id)
    group: str                 # Work | Library | Cache | Engines & models
    kind: str                  # Voiceover, Music, Voice, …
    name: str
    path: str
    size: int = 0
    modified: float = 0.0
    used_by: list = field(default_factory=list)     # e.g. characters that use a voice
    note: str = ""
    registry: str = ""         # how to delete: path | voice | designed | sound | learning | takes

    @property
    def age_days(self) -> float:
        return (time.time() - self.modified) / 86400 if self.modified else 0.0


def size_of(p: Path) -> int:
    try:
        if p.is_file():
            return p.stat().st_size
        total = 0
        for root, _dirs, files in os.walk(p):
            for f in files:
                try:
                    total += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _mtime(p: Path) -> float:
    try:
        if p.is_file():
            return p.stat().st_mtime
        best = p.stat().st_mtime
        for root, _dirs, files in os.walk(p):
            for f in files[:200]:
                try:
                    best = max(best, os.stat(os.path.join(root, f)).st_mtime)
                except OSError:
                    pass
        return best
    except OSError:
        return 0.0


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


# ------------------------------------------------------------------ scanning
def scan(output_dir: str | Path, include_models: bool = True) -> list[Item]:
    items: list[Item] = []
    out = Path(output_dir)
    voice_use = _voice_usage(out)
    if out.exists():
        for top in sorted(out.iterdir()):
            if top.name.startswith(".") or top.name in SKIP_TOP:
                continue
            kind = OUTPUT_KINDS.get(top.name)
            if kind and top.is_dir():
                for child in sorted(top.iterdir()):
                    if child.name.startswith(".") or (child.is_file() and child.suffix.lower() in INDEX_SUFFIXES):
                        continue                         # the category's own index files (library.json …)
                    items.append(Item(str(child), "Work", kind, child.name, str(child), size_of(child),
                                      _mtime(child), registry="path"))
                    takes = list(child.rglob(".takes")) if child.is_dir() else []
                    for t in takes:
                        items.append(Item(str(t), "Cache", "Re-take cache", f"{child.name} — cached takes", str(t),
                                          size_of(t), _mtime(t), registry="path",
                                          note="Speeds up re-generating; safe to delete"))
            elif top.is_dir():
                items.append(Item(str(top), "Work", "Transcript project", top.name, str(top), size_of(top),
                                  _mtime(top), registry="path"))
            fc = top / ".footage"
            if kind and fc.is_dir():
                items.append(Item(str(fc), "Cache", "Stock footage cache", "Video Maker — downloaded stock clips",
                                  str(fc), size_of(fc), _mtime(fc), registry="path",
                                  note="Downloaded again if a new video needs them"))
    items += _library(voice_use)
    tmp = _temp_dirs()
    for t in tmp:
        items.append(Item(str(t), "Cache", "Temporary files", t.name, str(t), size_of(t), _mtime(t), registry="path",
                          note="Left over from stopped jobs"))
    if include_models:
        items += _models()
    return items


def _voice_usage(out: Path) -> dict:
    """voice id → characters / voiceovers that use it."""
    use: dict[str, list[str]] = {}
    try:
        from .characters import all_characters

        for ch in all_characters():
            if ch.voice:
                use.setdefault(ch.voice, []).append(f"character “{ch.name}”")
                if ch.voice.startswith("my:"):
                    use.setdefault("hd:my:" + ch.voice[3:], []).append(f"character “{ch.name}”")
    except Exception:  # noqa: BLE001
        pass
    vo = out / "Voiceovers"
    if vo.exists():
        for f in list(vo.rglob("*.voice.json"))[:2000]:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ids = set((d.get("voices") or {}).values()) | {ln.get("voice") for ln in d.get("lines", [])
                                                            if ln.get("voice")}
            for vid in ids:
                use.setdefault(vid, []).append(f"voiceover “{f.parent.parent.name}”")
    return use


def _library(voice_use: dict) -> list[Item]:
    items: list[Item] = []
    try:
        from . import voicelab

        for cv in voicelab.library():
            used = sorted(set(voice_use.get(cv.id, []) + voice_use.get("hd:my:" + cv.slug, [])))
            items.append(Item(cv.id, "Library", "Learned voice", cv.name, str(cv.folder), size_of(cv.folder),
                              _mtime(cv.folder), used, registry="voice",
                              note=f"Consent record {cv.consent_id}" if cv.consent_id else ""))
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import hdvoice

        for dv in hdvoice.designed():
            vid = f"hd:d:{dv.slug}"
            items.append(Item(vid, "Library", "Designed voice", dv.name, str(dv.folder), size_of(dv.folder),
                              _mtime(dv.folder), sorted(set(voice_use.get(vid, []))), registry="designed"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import mysound

        for snd in mysound.all_sounds():
            items.append(Item(snd.id, "Library", "My sound", snd.name, str(snd.folder), size_of(snd.folder),
                              _mtime(snd.folder), registry="sound",
                              note="trained" if snd.status == "ready" else "recording style only"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import learning

        for it in learning.items():
            p = Path(it["file"])
            items.append(Item(it["id"], "Library", "Learning reference", it.get("name") or p.name, str(p),
                              size_of(p), _mtime(p), registry="learning", note=it.get("kind", "")))
    except Exception:  # noqa: BLE001
        pass
    return items


def _temp_dirs() -> list[Path]:
    import tempfile

    t = Path(tempfile.gettempdir())
    out = []
    try:
        for p in t.iterdir():
            if p.name.lower().startswith(("verbatim", "vbtm")) and p.is_dir():
                out.append(p)
    except OSError:
        pass
    return out


def _models() -> list[Item]:
    from .platform_info import models_dir, resource_root

    items: list[Item] = []
    m = models_dir()
    bundled = resource_root() / "models"
    for sub in sorted(m.iterdir()) if m.exists() else []:
        if not sub.is_dir():
            continue
        if sub.name in ("runtimes", "hdvoice"):
            for child in sorted(sub.iterdir()):
                if child.is_dir() and child.name != "designed":
                    kind = "Engine runtime" if sub.name == "runtimes" else "HD voice model"
                    items.append(Item(str(child), "Engines & models", kind, child.name, str(child), size_of(child),
                                      _mtime(child), registry="path",
                                      note="Downloaded again automatically when you next use it"))
            continue
        items.append(Item(str(sub), "Engines & models", "Model", sub.name, str(sub), size_of(sub), _mtime(sub),
                          registry="path", note="Downloaded again automatically when you next use it"))
    _ = bundled
    return items


# ------------------------------------------------------------------ deleting
def _trash(p: Path) -> bool:
    """Move to the system Trash / Recycle Bin. Returns False when the platform cannot."""
    try:
        from PySide6.QtCore import QFile

        return bool(QFile.moveToTrash(str(p)))
    except Exception:  # noqa: BLE001
        return False


def delete(items: list[Item], permanent: bool = False, output_dir: str | Path | None = None) -> dict:
    """Delete the chosen items. Returns {"deleted": n, "freed": bytes, "failed": [(name, reason)], "trashed": bool}."""
    done, freed, failed, trashed = 0, 0, [], not permanent
    running = _running_paths()
    for it in items:
        p = Path(it.path)
        if any(str(p).startswith(r) or r.startswith(str(p)) for r in running):
            failed.append((it.name, "in use by a running task"))
            continue
        try:
            if it.registry == "voice":
                from . import voicelab

                if not permanent and p.exists() and _trash(p):
                    pass
                voicelab.delete(it.id)
            elif it.registry == "designed":
                if not (not permanent and _trash(p)):
                    shutil.rmtree(p, ignore_errors=True)
            elif it.registry == "sound":
                from . import mysound

                if not permanent:
                    _trash(p)
                mysound.delete(it.id)
            elif it.registry == "learning":
                from . import learning

                if not permanent and p.exists():
                    _trash(p)
                learning.remove(it.id, output_dir)
            else:
                if not p.exists():
                    continue
                if permanent or not _trash(p):
                    if p.is_dir():
                        shutil.rmtree(p)
                    else:
                        p.unlink()
            done += 1
            freed += it.size
        except Exception as exc:  # noqa: BLE001
            failed.append((it.name, str(exc)[:160]))
    return {"deleted": done, "freed": freed, "failed": failed, "trashed": trashed}


_RUNNING: set[str] = set()


def mark_running(path: str | Path, on: bool = True):
    """Jobs register the folder they write to, so it cannot be deleted under them."""
    (_RUNNING.add if on else _RUNNING.discard)(str(path))


def _running_paths() -> set[str]:
    return set(_RUNNING)


def suggest_old(items: list[Item], days: int = 60, groups=("Work", "Cache")) -> list[Item]:
    """Old work and caches nobody touched for `days` days (library entries in use are never suggested)."""
    return [i for i in items if i.group in groups and i.age_days >= days and not i.used_by]


def unused_voices(items: list[Item]) -> list[Item]:
    return [i for i in items if i.registry in ("voice", "designed") and not i.used_by]


def totals(items: list[Item]) -> dict:
    t = {g: 0 for g in GROUPS}
    for i in items:
        t[i.group] = t.get(i.group, 0) + i.size
    return t


# ------------------------------------------------------------------ deleting one creation from the Library
def creation_target(it, output_dir: str | Path) -> tuple[list[Path], int]:
    """What to remove for one Library entry: its own run folder, or just its files when it lives in a shared
    folder. Never the output folder or a category folder."""
    out = Path(output_dir).resolve()
    protected = {out} | {(out / k).resolve() for k in OUTPUT_KINDS}
    folder = Path(it.folder).resolve() if getattr(it, "folder", "") else None
    if folder and folder.exists() and folder not in protected and out in folder.parents:
        return [folder], size_of(folder)
    files = [Path(p) for p in list(getattr(it, "files", {}).values()) + [getattr(it, "play", "")] if p]
    files = [f for f in dict.fromkeys(files) if f.exists() and out in f.resolve().parents]
    return files, sum(size_of(f) for f in files)


def delete_paths(paths: list[Path], permanent: bool = False) -> dict:
    items = [Item(str(p), "Work", "file", p.name, str(p), size_of(p), registry="path") for p in paths]
    return delete(items, permanent)
