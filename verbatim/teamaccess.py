# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Team access by approval (3.12): a new person types their email, Rakschit approves them in his VERBATIM.

Flow
1. First start on a new computer: the person enters their name and Infinite Story email and presses
   "Request access". VERBATIM makes a device key (kept in the system keychain) and sends the request to the
   access relay, which notes the approximate location of the request (city / region / country from the
   network address).
2. On Rakschit's computer (the admin key lives only there), VERBATIM shows the request — who, which computer,
   where from — with Approve / Deny.
3. Approve signs an access grant with the admin key. The person's VERBATIM picks it up within seconds, checks
   the signature against the admin public key built into the app, and unlocks. A relay cannot forge a grant.
4. Every start (and every 6 hours) VERBATIM checks in: Rakschit sees who is using it, the version, when and
   from where. Revoke in the admin screen and that computer locks at its next check-in.
5. Offline: a grant keeps working for `offline_days` (default 30) after the last successful check-in.

No relay reachable / not set up yet: the same thing works by copy-paste — the person sends their request code
(WhatsApp, Teams, email), Rakschit pastes it into "Approve a code" and sends back the approval code.

The relay is a tiny free service (cloud/access-relay — a Cloudflare Worker). It stores requests, check-ins and
grants; it cannot approve anyone. Configuration ships in assets/access.json: relay URL and admin public key(s).

Honest limits: the email is what the person types — Rakschit decides, seeing the name, computer and location.
This is an access gate in the app, not copy protection; keep installers and the repository private.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import socket
import time
from pathlib import Path

KEYRING_DEVICE = ("VERBATIM", "device-ed25519")
KEYRING_ADMIN = ("VERBATIM", "admin-ed25519")
DEFAULT = {"relay": "", "admin_keys": [], "domains": ["infinitestory.in"], "emails": ["rakschit@gmail.com"],
           "offline_days": 30, "grant_days": 365}


# ------------------------------------------------------------------ small helpers
def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def config() -> dict:
    cfg = dict(DEFAULT)
    try:
        from .platform_info import asset

        cfg.update(json.loads(asset("access.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    if os.environ.get("VERBATIM_ACCESS_RELAY"):
        cfg["relay"] = os.environ["VERBATIM_ACCESS_RELAY"]
    cfg["relay"] = (cfg.get("relay") or "").rstrip("/")
    cfg["domains"] = [d.lower().lstrip("@") for d in cfg.get("domains", [])]
    cfg["emails"] = [e.lower() for e in cfg.get("emails", [])]
    return cfg


def email_ok(email: str, cfg: dict | None = None) -> bool:
    cfg = cfg or config()
    e = (email or "").strip().lower()
    if "@" not in e or e.count("@") != 1 or " " in e:
        return False
    return e in cfg["emails"] or e.rsplit("@", 1)[1] in cfg["domains"]


def _data() -> Path:
    from .platform_info import user_data_dir

    return user_data_dir()


def _state_file() -> Path:
    return _data() / "access_grant.json"


def state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(d: dict):
    p = _state_file()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


# ------------------------------------------------------------------ keys
def _secret_get(slot) -> str:
    try:
        import keyring

        v = keyring.get_password(*slot)
        if v:
            return v
    except Exception:  # noqa: BLE001
        pass
    f = _data() / f".{slot[1]}.key"                    # no keychain (rare): a private file
    try:
        return f.read_text().strip()
    except OSError:
        return ""


def _secret_set(slot, value: str):
    try:
        import keyring

        keyring.set_password(*slot, value)
        return
    except Exception:  # noqa: BLE001
        pass
    f = _data() / f".{slot[1]}.key"
    f.write_text(value)
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass


def _secret_del(slot):
    try:
        import keyring

        keyring.delete_password(*slot)
    except Exception:  # noqa: BLE001
        pass
    try:
        (_data() / f".{slot[1]}.key").unlink()
    except OSError:
        pass


def _priv(raw: bytes):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(raw)


def _raw_pub(priv) -> bytes:
    from cryptography.hazmat.primitives import serialization

    return priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _new_key() -> bytes:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    k = Ed25519PrivateKey.generate()
    return k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                           serialization.NoEncryption())


def verify(pub_b64: str, msg: bytes, sig: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(unb64u(pub_b64)).verify(sig, msg)
        return True
    except (InvalidSignature, ValueError):
        return False


def device_key():
    raw = _secret_get(KEYRING_DEVICE)
    if not raw:
        raw = b64u(_new_key())
        _secret_set(KEYRING_DEVICE, raw)
    return _priv(unb64u(raw))


def device_pub() -> str:
    return b64u(_raw_pub(device_key()))


def device_id() -> str:
    return hashlib.sha256(unb64u(device_pub())).hexdigest()[:16]


def device_info() -> dict:
    from . import __version__

    name = socket.gethostname().split(".")[0]
    os_name = {"Darwin": "macOS", "Windows": "Windows"}.get(platform.system(), platform.system())
    return {"device_id": device_id(), "device_pub": device_pub(), "device_name": name,
            "os": f"{os_name} {platform.release()}", "machine": platform.machine(), "app_version": __version__}


# ------------------------------------------------------------------ grants
def make_grant(admin_priv, email: str, name: str, dev_id: str, dev_pub: str, days: int, by: str = "") -> str:
    payload = {"v": 1, "email": email.lower(), "name": name, "device_id": dev_id, "device_pub": dev_pub,
               "issued": int(time.time()), "expires": int(time.time() + days * 86400), "by": by}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "VBG1." + b64u(body) + "." + b64u(admin_priv.sign(body))


def check_grant(grant: str, cfg: dict | None = None, dev_id: str | None = None) -> dict | None:
    """The payload when the grant is genuine (signed by an admin key), for this device, and not expired."""
    cfg = cfg or config()
    try:
        tag, body, sig = grant.strip().split(".")
        if tag != "VBG1":
            return None
        raw = unb64u(body)
        if not any(verify(k, raw, unb64u(sig)) for k in cfg.get("admin_keys", [])):
            return None
        p = json.loads(raw)
    except (ValueError, json.JSONDecodeError):
        return None
    if p.get("device_id") != (dev_id or device_id()) or p.get("expires", 0) < time.time():
        return None
    if not email_ok(p.get("email", ""), cfg):
        return None
    return p


def accept_grant(grant: str) -> dict:
    p = check_grant(grant)
    if not p:
        raise ValueError("This approval code is not valid for this computer (or has expired).")
    st = state()
    st.update(grant=grant.strip(), email=p["email"], name=p.get("name", ""), expires=p["expires"],
              last_ok=time.time(), status="approved")
    _save_state(st)
    return p


def valid() -> bool:
    """Approved, genuine, not expired, and checked in recently enough."""
    st = state()
    cfg = config()
    if not st.get("grant") or not check_grant(st["grant"], cfg):
        return False
    if cfg.get("relay"):
        return time.time() - float(st.get("last_ok", 0)) < float(cfg.get("offline_days", 30)) * 86400
    return True


def signed_in_email() -> str:
    return state().get("email", "") if valid() else ""


def forget():
    """Sign out / revoke on this computer."""
    try:
        _state_file().unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ relay (requests, status, check-ins)
def _http(method: str, path: str, body: dict | None = None, headers: dict | None = None, timeout=12) -> dict:
    import requests

    cfg = config()
    if not cfg["relay"]:
        raise RuntimeError("No access relay is set up in this build.")
    r = requests.request(method, cfg["relay"] + path, json=body, headers=headers or {}, timeout=timeout)
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", r.text)
        except ValueError:
            msg = r.text
        raise RuntimeError(f"Access service: {msg[:200]}")
    return r.json() if r.content else {}


def request_access(email: str, name: str) -> dict:
    email = email.strip().lower()
    if not email_ok(email):
        raise ValueError("Use your Infinite Story email address (name@infinitestory.in).")
    if not name.strip():
        raise ValueError("Enter your name.")
    info = device_info()
    body = {**info, "email": email, "name": name.strip(), "ts": int(time.time())}
    msg = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    body["sig"] = b64u(device_key().sign(msg))
    res = _http("POST", "/v1/request", body)
    st = state()
    st.update(email=email, name=name.strip(), status="pending", requested=time.time())
    _save_state(st)
    return res


def poll() -> str:
    """'approved' | 'pending' | 'denied' | 'revoked' | 'none' — and stores a new grant when one arrived."""
    did = device_id()
    res = _http("GET", f"/v1/status?device_id={did}")
    s = res.get("state", "none")
    if s == "approved" and res.get("grant"):
        accept_grant(res["grant"])
    elif s in ("denied", "revoked"):
        forget()
        st = {"status": s, "email": res.get("email", "")}
        _save_state(st)
    return s


def checkin() -> str:
    """'ok' | 'revoked' | 'offline'. Updates last_ok on success; forgets the grant when revoked."""
    st = state()
    if not st.get("grant"):
        return "none"
    info = device_info()
    ts = int(time.time())
    msg = f"checkin|{info['device_id']}|{ts}".encode()
    try:
        res = _http("POST", "/v1/checkin", {"device_id": info["device_id"], "ts": ts,
                                             "app_version": info["app_version"], "os": info["os"],
                                             "device_name": info["device_name"],
                                             "sig": b64u(device_key().sign(msg))})
    except Exception:  # noqa: BLE001
        return "offline"
    if res.get("state") == "revoked":
        forget()
        _save_state({"status": "revoked", "email": st.get("email", "")})
        return "revoked"
    if res.get("grant") and res["grant"] != st.get("grant") and check_grant(res["grant"]):
        st["grant"] = res["grant"]                       # renewed by the admin
        st["expires"] = check_grant(res["grant"])["expires"]
    st["last_ok"] = time.time()
    _save_state(st)
    return "ok"


# ------------------------------------------------------------------ copy-paste mode (no relay)
def request_code(email: str, name: str) -> str:
    email = email.strip().lower()
    if not email_ok(email):
        raise ValueError("Use your Infinite Story email address (name@infinitestory.in).")
    info = device_info()
    body = {"email": email, "name": name.strip(), "device_id": info["device_id"], "device_pub": info["device_pub"],
            "device_name": info["device_name"], "os": info["os"], "ts": int(time.time())}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    st = state()
    st.update(email=email, name=name.strip(), status="pending", requested=time.time())
    _save_state(st)
    return "VBR1." + b64u(raw) + "." + b64u(device_key().sign(raw))


def read_request_code(code: str) -> dict:
    tag, body, sig = code.strip().split(".")
    if tag != "VBR1":
        raise ValueError("That is not a VERBATIM request code.")
    raw = unb64u(body)
    req = json.loads(raw)
    if not verify(req["device_pub"], raw, unb64u(sig)) or \
            hashlib.sha256(unb64u(req["device_pub"])).hexdigest()[:16] != req["device_id"]:
        raise ValueError("The request code is damaged.")
    return req


# ------------------------------------------------------------------ admin (only Rakschit's computer)
def admin_key():
    raw = _secret_get(KEYRING_ADMIN)
    return _priv(unb64u(raw)) if raw else None


def admin_pub() -> str:
    k = admin_key()
    return b64u(_raw_pub(k)) if k else ""


def is_admin() -> bool:
    pub = admin_pub()
    return bool(pub) and pub in config().get("admin_keys", [])


def create_admin_key() -> str:
    """Once, on Rakschit's computer. Returns the public key that goes into the build and the relay."""
    if admin_key() is None:
        _secret_set(KEYRING_ADMIN, b64u(_new_key()))
    return admin_pub()


def export_admin_key() -> str:
    raw = _secret_get(KEYRING_ADMIN)
    if not raw:
        raise RuntimeError("This computer has no admin key.")
    return "VBADMIN1." + raw


def import_admin_key(text: str) -> str:
    t = text.strip()
    if not t.startswith("VBADMIN1."):
        raise ValueError("Not a VERBATIM admin key.")
    _priv(unb64u(t.split(".", 1)[1]))                 # validates
    _secret_set(KEYRING_ADMIN, t.split(".", 1)[1])
    return admin_pub()


def _admin_headers(method: str, path: str, body: dict | None) -> dict:
    k = admin_key()
    if k is None:
        raise PermissionError("Only the VERBATIM admin computer can do this.")
    ts = str(int(time.time()))
    h = hashlib.sha256(json.dumps(body or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    msg = f"{method}\n{path}\n{ts}\n{h}".encode()
    return {"X-VB-Admin": f"{ts}.{admin_pub()}.{b64u(k.sign(msg))}"}


def admin_call(method: str, path: str, body: dict | None = None) -> dict:
    return _http(method, path, body, _admin_headers(method, path.split("?")[0], body))


def admin_overview() -> dict:
    """{"requests": [...pending/denied...], "devices": [...approved with last check-in and location...]}"""
    return admin_call("GET", "/v1/admin/list")


def approve(req: dict, days: int | None = None) -> str:
    """Sign a grant for a request (from the relay list or a pasted code). Sends it to the relay when there is
    one; always returns the approval code (for copy-paste)."""
    k = admin_key()
    if k is None:
        raise PermissionError("Only the VERBATIM admin computer can approve.")
    cfg = config()
    if not email_ok(req["email"], cfg):
        raise ValueError(f"{req['email']} is not an Infinite Story address.")
    grant = make_grant(k, req["email"], req.get("name", ""), req["device_id"], req["device_pub"],
                       int(days or cfg.get("grant_days", 365)), by=admin_pub()[:8])
    if cfg["relay"]:
        try:
            admin_call("POST", "/v1/admin/decide", {"device_id": req["device_id"], "decision": "approve",
                                                    "grant": grant})
        except Exception:  # noqa: BLE001 — copy-paste still works
            pass
    return grant


def deny(device_id_: str):
    admin_call("POST", "/v1/admin/decide", {"device_id": device_id_, "decision": "deny"})


def revoke(device_id_: str):
    admin_call("POST", "/v1/admin/decide", {"device_id": device_id_, "decision": "revoke"})


def where(d: dict) -> str:
    loc = d.get("location") or {}
    parts = [loc.get("city"), loc.get("region"), loc.get("country")]
    return ", ".join(p for p in parts if p) or "unknown"
