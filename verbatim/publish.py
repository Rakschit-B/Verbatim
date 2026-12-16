# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Publish an update from inside VERBATIM (3.8).

Point it at a build folder (the one with the DMG, the Setup.exe, latest.json, the source zip and SHA256SUMS.txt).
It checks every file against SHA256SUMS.txt, creates the GitHub release v<version> (or reuses it), uploads the
files that are not there yet, and marks it latest — after which every installed VERBATIM offers the update.

It needs a GitHub fine-grained personal access token for the repository with "Contents: Read and write". The
token is kept in the operating system's keychain (never in a file, never in logs) and is only sent to
api.github.com / uploads.github.com.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
DEFAULT_REPO = "Rakschit-B/Verbatim"
KEYRING = ("VERBATIM", "github-release-token")


def get_token() -> str:
    try:
        import keyring

        return keyring.get_password(*KEYRING) or ""
    except Exception:
        return ""


def set_token(token: str):
    import keyring

    if token:
        keyring.set_password(*KEYRING, token.strip())
    else:
        try:
            keyring.delete_password(*KEYRING)
        except Exception:
            pass


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def inspect(folder: str | Path) -> dict:
    """What would be published, after checking every checksum. Raises if anything is off."""
    d = Path(folder)
    man = d / "latest.json"
    if not man.exists():
        raise ValueError("This folder has no latest.json — choose the build folder (e.g. “VERBATIM 3.8.0”).")
    manifest = json.loads(man.read_text(encoding="utf-8"))
    ver = manifest["version"]
    files = [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in (".dmg", ".exe", ".zip", ".json", ".txt")
             and not p.name.startswith(".") and not p.name.upper().startswith("STEPS")]
    sums = {}
    s = d / "SHA256SUMS.txt"
    if s.exists():
        for ln in s.read_text().splitlines():
            if "  " in ln:
                h, name = ln.split("  ", 1)
                sums[name.strip().lstrip("*")] = h.strip().lower()
    bad = []
    for p in files:
        if p.name in sums and p.name != "SHA256SUMS.txt" and _sha(p) != sums[p.name]:
            bad.append(p.name)
    if bad:
        raise ValueError("These files do not match SHA256SUMS.txt (incomplete copy?): " + ", ".join(bad))
    for key, a in manifest.get("assets", {}).items():
        name = a["url"].rsplit("/", 1)[-1]
        p = d / name
        if not p.exists():
            raise ValueError(f"latest.json lists {name} ({key}) but it is not in the folder.")
        if _sha(p) != a["sha256"].lower():
            raise ValueError(f"{name} does not match the checksum in latest.json.")
        if f"/v{ver}/" not in a["url"]:
            raise ValueError(f"latest.json points {name} at the wrong release ({a['url']}).")
    return {"version": ver, "notes": manifest.get("notes", ""), "files": sorted(files, key=lambda p: p.name),
            "repo": _repo_of(manifest)}


def _repo_of(manifest: dict) -> str:
    for a in manifest.get("assets", {}).values():
        u = a.get("url", "")
        if u.startswith("https://github.com/"):
            parts = u.split("/")
            return f"{parts[3]}/{parts[4]}"
    return DEFAULT_REPO


def publish(folder: str | Path, token: str = "", repo: str = "", progress=None) -> str:
    """Create/update the release and upload the files. Returns the release page URL."""
    import requests

    say = progress or (lambda f, m: None)
    info = inspect(folder)
    repo = repo or info["repo"]
    token = token or get_token()
    if not token:
        raise ValueError("Add a GitHub token first (Settings › Updates › Publish).")
    tag = f"v{info['version']}"
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "VERBATIM"}
    say(0.01, f"Connecting to GitHub ({repo})…")
    r = requests.get(f"{API}/repos/{repo}/releases/tags/{tag}", headers=h, timeout=30)
    if r.status_code == 404:
        r = requests.post(f"{API}/repos/{repo}/releases", headers=h, timeout=30, json={
            "tag_name": tag, "target_commitish": "main", "name": f"VERBATIM {info['version']}",
            "body": info["notes"] or f"VERBATIM {info['version']}", "draft": False, "prerelease": False,
            "make_latest": "true"})
    if r.status_code in (401, 403):
        raise RuntimeError("GitHub refused the token — it needs “Contents: Read and write” on " + repo + ".")
    r.raise_for_status()
    rel = r.json()
    have = {a["name"]: a for a in rel.get("assets", [])}
    total = sum(p.stat().st_size for p in info["files"] if p.name not in have) or 1
    sent = 0
    for p in info["files"]:
        if p.name in have:
            if have[p.name].get("size") == p.stat().st_size:
                continue
            requests.delete(f"{API}/repos/{repo}/releases/assets/{have[p.name]['id']}", headers=h, timeout=30)
        size = p.stat().st_size

        uh = dict(h, **{"Content-Type": "application/octet-stream"})
        with open(p, "rb") as f:
            body = _Progress(f, size, lambda done, p=p, base=sent, size=size: say(
                min(0.99, (base + done) / total), f"Uploading {p.name}: {done / 1e6:.0f} of {size / 1e6:.0f} MB"))
            u = requests.post(f"{UPLOADS}/repos/{repo}/releases/{rel['id']}/assets", params={"name": p.name},
                              headers=uh, data=body, timeout=(30, 900))
        if u.status_code >= 300:
            raise RuntimeError(f"Upload of {p.name} failed: {u.status_code} {u.text[:200]}")
        sent += size
    requests.patch(f"{API}/repos/{repo}/releases/{rel['id']}", headers=h, timeout=30, json={"make_latest": "true"})
    say(1.0, "Published")
    return rel.get("html_url", f"https://github.com/{repo}/releases/tag/{tag}")


class _Progress:
    """A file body with a known length (so requests sends Content-Length, not chunked) that reports progress."""

    def __init__(self, f, size: int, cb):
        self.f, self.size, self.cb, self.done = f, size, cb, 0

    def __len__(self):
        return self.size

    def read(self, n: int = -1) -> bytes:
        b = self.f.read(n if n and n > 0 else 1 << 20)
        self.done += len(b)
        self.cb(self.done)
        return b


def install_from_file(path: str | Path) -> str:
    """Install a DMG / Setup.exe chosen by hand. Checked against SHA256SUMS.txt or latest.json beside it if present."""
    from . import updater

    p = Path(path)
    expected = ""
    s = p.with_name("SHA256SUMS.txt")
    if s.exists():
        for ln in s.read_text().splitlines():
            if ln.strip().endswith(p.name):
                expected = ln.split()[0].lower()
    m = p.with_name("latest.json")
    version = "manual"
    if m.exists():
        man = json.loads(m.read_text(encoding="utf-8"))
        version = man.get("version", version)
        for a in man.get("assets", {}).values():
            if a["url"].endswith("/" + p.name):
                expected = expected or a["sha256"].lower()
    if expected and _sha(p) != expected:
        raise RuntimeError(f"{p.name} does not match its checksum — not installed.")
    info = updater.UpdateInfo(version, "", p.as_uri(), expected, {})
    return updater.install(p, info)
