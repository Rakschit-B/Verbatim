# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Infinite Story sign-in (3.12): VERBATIM is an internal tool — only the Infinite Story team may use it.

How it works
* First start: "Sign in with Microsoft". VERBATIM shows a short code; you enter it at microsoft.com/devicelogin
  and sign in with your Infinite Story account — Microsoft handles the password, Authenticator / SMS / email
  one-time code (whatever your account uses) and multi-factor rules. VERBATIM never sees the password.
* Accepted: any @infinitestory.in account (and, when the tenant ID is set, only from the Infinite Story
  Microsoft 365 tenant), plus named addresses (rakschit@gmail.com).
* VERBATIM then remembers you. Every start it quietly re-checks with Microsoft (refresh token in the system
  keychain); if Microsoft says the account is disabled or removed, access ends. Offline, the last check stays
  valid for 14 days.
* Settings › Account: who is signed in, Sign out.

Limits (honest): this is a gate in the app, not copy protection — someone who can modify the app can remove
it. Keep the installers and the GitHub repository private, and disable leavers' Microsoft accounts.

Configuration ships inside the build (assets/auth.json): client_id (the Entra app registration), tenant_id
(Infinite Story's Microsoft 365 tenant), domains, emails.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

AUTHORITY = "https://login.microsoftonline.com/{tenant}"
SCOPES = ["User.Read"]
KEYRING = ("VERBATIM", "microsoft-token-cache")
OFFLINE_DAYS = 14
DEFAULT = {"client_id": "", "tenant_id": "", "domains": ["infinitestory.in"], "emails": ["rakschit@gmail.com"]}


# ------------------------------------------------------------------ configuration
def config() -> dict:
    cfg = dict(DEFAULT)
    try:
        from .platform_info import asset

        cfg.update(json.loads((asset("auth.json")).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    try:                                                  # the admin hub's client ID, if set on this computer
        from .team import client_id

        cfg["client_id"] = cfg.get("client_id") or client_id()
    except Exception:  # noqa: BLE001
        pass
    if os.environ.get("VERBATIM_AUTH_CLIENT_ID"):
        cfg["client_id"] = os.environ["VERBATIM_AUTH_CLIENT_ID"]
    cfg["domains"] = [d.lower().lstrip("@") for d in cfg.get("domains", [])]
    cfg["emails"] = [e.lower() for e in cfg.get("emails", [])]
    return cfg


def allowed(email: str, tid: str = "", cfg: dict | None = None) -> bool:
    cfg = cfg or config()
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return False
    if e in cfg["emails"]:
        return True
    dom = e.rsplit("@", 1)[1]
    if dom not in cfg["domains"]:
        return False
    tenant = (cfg.get("tenant_id") or "").lower()
    return not tenant or (tid or "").lower() == tenant


def exempt() -> bool:
    """Developer runs and the test suite are not gated."""
    return bool(os.environ.get("VERBATIM_DEV")) or "pytest" in sys.modules or not getattr(sys, "frozen", False) \
        and not os.environ.get("VERBATIM_FORCE_SIGNIN")


# ------------------------------------------------------------------ remembered session
def _session_file() -> Path:
    from .platform_info import user_data_dir

    return user_data_dir() / "account.json"


def session() -> dict:
    try:
        return json.loads(_session_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_session(d: dict):
    p = _session_file()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def signed_in_email() -> str:
    return session().get("email", "")


def valid_offline() -> bool:
    s = session()
    return bool(s.get("email")) and allowed(s["email"], s.get("tid", "")) and \
        time.time() - float(s.get("verified", 0)) < OFFLINE_DAYS * 86400


def sign_out():
    try:
        _session_file().unlink()
    except OSError:
        pass
    try:
        import keyring

        keyring.delete_password(*KEYRING)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ Microsoft (MSAL device code)
def _cache():
    import msal

    c = msal.SerializableTokenCache()
    try:
        import keyring

        blob = keyring.get_password(*KEYRING)
        if blob:
            c.deserialize(blob)
    except Exception:  # noqa: BLE001
        pass
    return c


def _persist(c):
    if c.has_state_changed:
        try:
            import keyring

            keyring.set_password(*KEYRING, c.serialize())
        except Exception:  # noqa: BLE001 — no keychain: the 14-day session still works
            pass


def _app(cfg: dict, cache=None):
    import msal

    if not cfg.get("client_id"):
        raise RuntimeError("VERBATIM sign-in is not configured in this build (no Microsoft app ID).")
    tenant = cfg.get("tenant_id") or "common"
    if cfg["emails"] and tenant != "common":
        tenant = "common"          # personal addresses on the list (e.g. Gmail) need the common endpoint
    return msal.PublicClientApplication(cfg["client_id"], authority=AUTHORITY.format(tenant=tenant),
                                        token_cache=cache)


class SignIn:
    """start() → {"user_code", "verification_uri", "message"}; finish() blocks until approved → email."""

    def __init__(self):
        self.cfg = config()
        self.cache = _cache()
        self.app = _app(self.cfg, self.cache)
        self.flow = None

    def start(self) -> dict:
        self.flow = self.app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in self.flow:
            raise RuntimeError(self.flow.get("error_description") or "Microsoft did not start the sign-in.")
        return self.flow

    def finish(self) -> str:
        res = self.app.acquire_token_by_device_flow(self.flow)
        return _accept(res, self.cfg, self.cache)


def _accept(res: dict, cfg: dict, cache) -> str:
    if "error" in res:
        raise RuntimeError(res.get("error_description") or res["error"])
    c = res.get("id_token_claims") or {}
    email = (c.get("preferred_username") or c.get("email") or c.get("upn") or "").lower()
    tid = c.get("tid", "")
    if not allowed(email, tid, cfg):
        raise PermissionError(f"{email or 'This account'} is not an Infinite Story account. VERBATIM is for the "
                              "Infinite Story team only.")
    _persist(cache)
    _save_session({"email": email, "name": c.get("name", ""), "tid": tid, "verified": time.time(),
                   "first": session().get("first") or time.time()})
    return email


def recheck() -> str:
    """Quiet check with Microsoft (no UI). 'ok' | 'offline' | 'revoked' | 'none'."""
    s = session()
    if not s.get("email"):
        return "none"
    try:
        cfg = config()
        cache = _cache()
        app = _app(cfg, cache)
        acct = next((a for a in app.get_accounts() if a.get("username", "").lower() == s["email"]), None)
        if not acct:
            return "offline" if valid_offline() else "none"
        res = app.acquire_token_silent(SCOPES, account=acct)
    except Exception:  # noqa: BLE001 — no network / no keychain
        return "offline" if valid_offline() else "none"
    if not res:
        return "offline" if valid_offline() else "none"
    if "error" in res:
        if res.get("error") in ("invalid_grant", "interaction_required"):
            sign_out()
            return "revoked"
        return "offline" if valid_offline() else "none"
    try:
        _accept(res, cfg, cache)
    except PermissionError:
        sign_out()
        return "revoked"
    return "ok"


def configured() -> bool:
    """A sign-in route exists in this build: the approval relay / admin key, or a Microsoft app ID."""
    from . import teamaccess

    tc = teamaccess.config()
    return bool(tc.get("admin_keys")) or bool(config().get("client_id"))


def needs_sign_in() -> bool:
    if exempt():
        return False
    if not configured():          # 3.12: until the admin key / relay are set up (January), VERBATIM stays open
        return False
    from . import teamaccess

    return not (teamaccess.valid() or (config().get("client_id") and valid_offline()))


def current_user() -> str:
    """Who is using VERBATIM on this computer (approval grant first, then Microsoft sign-in)."""
    from . import teamaccess

    return teamaccess.signed_in_email() or signed_in_email()


def recheck_any() -> str:
    """Background check: 'ok' | 'offline' | 'revoked' | 'none'."""
    from . import teamaccess

    if teamaccess.state().get("grant"):
        r = teamaccess.checkin()
        if r == "offline":
            return "offline" if teamaccess.valid() else "none"
        return r
    if config().get("client_id") and session().get("email"):
        return recheck()
    return "none"


def sign_out_all():
    from . import teamaccess

    teamaccess.forget()
    sign_out()
