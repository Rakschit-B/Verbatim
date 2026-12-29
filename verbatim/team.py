# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Team learning (3.10): everyone's learning, pooled by the admin.

Each person: "Share my learning" → a .verbatimlearn pack (their Learning library, characters, voice styles,
pronunciations and music taste — never their cloned voices unless they tick it) saved to the team folder
(OneDrive / SharePoint / Google Drive) or sent to the admin.

Admin only (Microsoft sign-in, rakschit@infinitestory.in or rakschit@gmail.com): collect every pack, merge them
into one team pack, download it, apply it to this computer. A team pack placed in the app's assets
(assets/learning/team.verbatimlearn) is applied once by every new installed version — that is how "the next run
uses all the learnings".

Sign-in uses Microsoft's device-code flow (MSAL): VERBATIM shows a short code, you enter it at
microsoft.com/devicelogin and approve with Microsoft Authenticator. Needs a one-time app registration (client ID).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import time
import zipfile
from pathlib import Path

ADMINS = {"rakschit@infinitestory.in", "rakschit@gmail.com"}
EXT = ".verbatimlearn"
AUTHORITY = "https://login.microsoftonline.com/common"      # work (infinitestory.in) and personal accounts
SCOPES = ["User.Read"]


# ------------------------------------------------------------------ packs
def _data():
    from .platform_info import user_data_dir

    return user_data_dir()


def team_dir() -> Path:
    d = _data() / "team"
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_pack(dest_dir: str | Path, person: str, output_dir: str | Path | None = None,
                include_voices: bool = False) -> Path:
    """This computer's learning → one .verbatimlearn file in dest_dir."""
    from . import learning

    stamp = time.strftime("%Y%m%d-%H%M")
    safe = "".join(c if c.isalnum() or c in "-_ " else " " for c in person).strip() or "someone"
    out = Path(dest_dir) / f"{safe} — {stamp}{EXT}"
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        items = learning.items()
        for it in items:
            z.write(it["file"], f"learning/{Path(it['file']).parent.name}/{Path(it['file']).name}")
        z.writestr("learning/index.json", json.dumps(items, ensure_ascii=False, indent=1))
        counts["learning"] = len(items)
        for name, sub in (("characters/characters.json", "characters/characters.json"),
                          ("pronunciations.json", "pronunciations.json")):
            p = _data() / sub
            if p.exists():
                z.write(p, name)
        ds = _data() / "delivery" / "styles.json"
        if ds.exists():
            z.write(ds, "delivery/styles.json")            # 3.11 delivery styles (numbers only)
        styles = sorted((_data() / "voice_styles").glob("*.json"))
        for p in styles:
            z.write(p, f"voice_styles/{p.name}")
        counts["styles"] = len(styles)
        if output_dir:
            t = Path(output_dir) / "Music Studio" / "taste.json"
            if t.exists():
                z.write(t, "taste.json")
        if include_voices:
            from . import voicelab

            n = 0
            for cv in voicelab.library():
                if cv.consent_id:
                    for f in cv.folder.glob("*"):
                        if f.is_file():
                            z.write(f, f"voices/{cv.folder.name}/{f.name}")
                    n += 1
            counts["voices"] = n
        z.writestr("manifest.json", json.dumps({"person": person, "machine": platform.node(), "made": stamp,
                                                "app": _version(), "counts": counts}, indent=1))
    return out


def _version() -> str:
    from . import __version__

    return __version__


def read_manifest(pack: str | Path) -> dict:
    with zipfile.ZipFile(pack) as z:
        m = json.loads(z.read("manifest.json"))
    m["file"] = str(pack)
    return m


def collect(folder: str | Path) -> list[dict]:
    """Every pack in a team folder (and its sub-folders), newest first."""
    out = []
    for p in sorted(Path(folder).rglob(f"*{EXT}"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            out.append(read_manifest(p))
        except Exception:  # noqa: BLE001
            pass
    return out


def merge(packs: list[str | Path], dest: str | Path, admin: str) -> Path:
    """Many packs → one team pack: every learning file once (by content), characters and pronunciations
    combined (latest wins on a clash), taste events concatenated, styles united."""
    dest = Path(dest)
    seen, items, chars, pron, styles, events, people = set(), [], {}, {}, {}, [], []
    delivery: dict = {}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as out:
        for pk in packs:
            with zipfile.ZipFile(pk) as z:
                names = set(z.namelist())
                man = json.loads(z.read("manifest.json")) if "manifest.json" in names else {}
                people.append(man.get("person", Path(pk).stem))
                idx = json.loads(z.read("learning/index.json")) if "learning/index.json" in names else []
                for it in idx:
                    arc = f"learning/{Path(it['file']).parent.name}/{Path(it['file']).name}"
                    if arc not in names:
                        continue
                    data = z.read(arc)
                    h = hashlib.sha256(data).hexdigest()
                    if h in seen:
                        continue
                    seen.add(h)
                    out.writestr(arc, data)
                    it = dict(it, file=arc, shared_by=man.get("person", ""))
                    items.append(it)
                if "characters/characters.json" in names:
                    for c in json.loads(z.read("characters/characters.json")):
                        chars[c["name"].strip().lower()] = c
                if "pronunciations.json" in names:
                    pron.update(json.loads(z.read("pronunciations.json")))
                if "taste.json" in names:
                    events += json.loads(z.read("taste.json")).get("events", [])
                if "delivery/styles.json" in names:
                    for d in json.loads(z.read("delivery/styles.json")):
                        delivery[d.get("id", "")] = d
                for n in names:
                    if n.startswith("voice_styles/") and n.endswith(".json"):
                        styles[Path(n).name] = z.read(n)
                    elif n.startswith("voices/") and n not in out.namelist():
                        out.writestr(n, z.read(n))
        out.writestr("learning/index.json", json.dumps(items, ensure_ascii=False, indent=1))
        out.writestr("characters/characters.json", json.dumps(list(chars.values()), ensure_ascii=False, indent=1))
        out.writestr("pronunciations.json", json.dumps(pron, ensure_ascii=False, indent=1))
        out.writestr("delivery/styles.json", json.dumps(list(delivery.values()), ensure_ascii=False, indent=1))
        out.writestr("taste.json", json.dumps({"events": sorted(events, key=lambda e: e.get("t", 0))[-6000:]}))
        for n, data in styles.items():
            out.writestr(f"voice_styles/{n}", data)
        out.writestr("manifest.json", json.dumps({"person": f"Team ({len(people)} packs)", "people": people,
                                                  "merged_by": admin, "made": time.strftime("%Y%m%d-%H%M"),
                                                  "app": _version(), "team": True,
                                                  "counts": {"learning": len(items), "characters": len(chars),
                                                             "styles": len(styles)}}, indent=1))
    return dest


def apply(pack: str | Path, output_dir: str | Path | None = None) -> dict:
    """Install a pack on this computer: learning items, characters, styles, pronunciations, taste."""
    from . import learning

    root = learning.root()
    have = {hashlib.sha256(Path(i["file"]).read_bytes()).hexdigest() for i in learning.items()}
    added = {"learning": 0, "characters": 0, "styles": 0, "pronunciations": 0}
    with zipfile.ZipFile(pack) as z:
        names = set(z.namelist())
        idx = json.loads(z.read("learning/index.json")) if "learning/index.json" in names else []
        cur = learning.items()
        for it in idx:
            arc = it["file"] if it["file"] in names else \
                f"learning/{Path(it['file']).parent.name}/{Path(it['file']).name}"
            if arc not in names:
                continue
            data = z.read(arc)
            if hashlib.sha256(data).hexdigest() in have:
                continue
            dest = root / it.get("kind", "music") / Path(arc).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            cur.insert(0, dict(it, file=str(dest), team=True))
            added["learning"] += 1
        learning._save(cur)
        if "characters/characters.json" in names:
            from . import characters

            mine = {c.name.lower() for c in characters.all_characters()}
            for c in json.loads(z.read("characters/characters.json")):
                if c["name"].strip().lower() not in mine and not str(c.get("voice", "")).startswith("my:"):
                    c["id"] = ""
                    characters.save(characters.Character(**{k: v for k, v in c.items()
                                                            if k in characters.Character.__dataclass_fields__}))
                    added["characters"] += 1
        sd = _data() / "voice_styles"
        sd.mkdir(parents=True, exist_ok=True)
        for n in names:
            if n.startswith("voice_styles/") and n.endswith(".json") and not (sd / Path(n).name).exists():
                (sd / Path(n).name).write_bytes(z.read(n))
                added["styles"] += 1
        if "delivery/styles.json" in names:
            from . import prosody

            have_ids = {x.id for x in prosody.mine()}
            added["delivery"] = 0
            for d in json.loads(z.read("delivery/styles.json")):
                if d.get("id") and d["id"] not in have_ids:
                    try:
                        prosody.save(prosody.Style(**{k: v for k, v in d.items()
                                                      if k in prosody.Style.__dataclass_fields__}))
                        added["delivery"] += 1
                    except TypeError:
                        pass
        if "pronunciations.json" in names:
            from .voiceover import pronunciations, save_pronunciations

            p = pronunciations()
            new = json.loads(z.read("pronunciations.json"))
            added["pronunciations"] = len(set(new) - set(p))
            save_pronunciations({**new, **p})
        if output_dir and "taste.json" in names:
            from . import taste

            t = taste.load(output_dir)
            known = {(e.get("t"), e.get("e")) for e in t.get("events", [])}
            t["events"] = sorted(t.get("events", []) + [e for e in json.loads(z.read("taste.json")).get("events", [])
                                                        if (e.get("t"), e.get("e")) not in known],
                                 key=lambda e: e.get("t", 0))[-6000:]
            taste.path(output_dir).write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    return added


def apply_bundled(output_dir=None) -> dict | None:
    """Once per installed version: the team pack the admin bundled into this build."""
    from .platform_info import asset

    pack = asset("learning") / f"team{EXT}"
    flag = team_dir() / f"applied-{_version()}"
    if not pack.exists() or flag.exists():
        return None
    try:
        res = apply(pack, output_dir)
    except Exception as exc:  # noqa: BLE001
        res = {"error": str(exc)}
    flag.write_text(json.dumps(res))
    return res


# ------------------------------------------------------------------ admin sign-in (Microsoft)
def client_id() -> str:
    try:
        return json.loads((team_dir() / "admin.json").read_text()).get("client_id", "")
    except (OSError, ValueError):
        return os.environ.get("VERBATIM_ADMIN_CLIENT_ID", "")


def set_client_id(cid: str):
    (team_dir() / "admin.json").write_text(json.dumps({"client_id": cid.strip()}))


class AdminSignIn:
    """Device-code sign-in. start() → (user_code, url, message); finish() blocks until approved → email."""

    def __init__(self, cid: str = ""):
        import msal

        self.cid = cid or client_id()
        if not self.cid:
            raise RuntimeError("Add the Microsoft app (client) ID first — see “How to set up admin sign-in”.")
        self.app = msal.PublicClientApplication(self.cid, authority=AUTHORITY)
        self.flow = None

    def start(self) -> dict:
        self.flow = self.app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in self.flow:
            raise RuntimeError(self.flow.get("error_description") or "Microsoft did not start the sign-in.")
        return self.flow

    def finish(self) -> str:
        res = self.app.acquire_token_by_device_flow(self.flow)
        if "error" in res:
            raise RuntimeError(res.get("error_description") or res["error"])
        claims = res.get("id_token_claims") or {}
        email = (claims.get("preferred_username") or claims.get("email") or claims.get("upn") or "").lower()
        if email not in ADMINS:
            raise PermissionError(f"{email or 'This account'} is not a VERBATIM admin.")
        _session["email"], _session["until"] = email, time.time() + 8 * 3600
        return email


_session: dict = {}


def admin_email() -> str:
    """The signed-in admin for this app session (8 h), or ''."""
    return _session.get("email", "") if _session.get("until", 0) > time.time() else ""


def sign_out():
    _session.clear()
