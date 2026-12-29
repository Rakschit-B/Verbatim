// VERBATIM access relay — Cloudflare Worker (free plan) with one KV namespace bound as ACCESS.
// © 2026 Infinite Story LLP. Stores access requests, approvals (signed by the admin key on Rakschit's computer)
// and check-ins with the approximate location Cloudflare derives from the network address.
// It cannot approve anyone: grants are signed by the admin key, which never leaves the admin's computer, and
// every VERBATIM checks that signature itself.
//
// Settings (Workers › your worker › Settings › Variables):
//   ADMIN_KEYS   comma-separated admin public keys (from VERBATIM › Settings › Team access › Admin key)
//   DOMAINS      comma-separated allowed email domains, default "infinitestory.in"
//   EMAILS       comma-separated extra allowed addresses, default "rakschit@gmail.com"

const enc = new TextEncoder();

function b64uToBytes(s) {
  s = s.replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function verifyEd25519(pubB64u, msg, sigB64u) {
  try {
    const key = await crypto.subtle.importKey("raw", b64uToBytes(pubB64u), { name: "Ed25519" }, false, ["verify"]);
    return await crypto.subtle.verify({ name: "Ed25519" }, key, b64uToBytes(sigB64u), enc.encode(msg));
  } catch (e) {
    return false;
  }
}

async function sha256hex(s) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode(s));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Python's json.dumps(sort_keys=True, separators=(",", ":")) for flat/nested plain objects
function canon(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(canon).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}";
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
}

function where(request) {
  const cf = request.cf || {};
  return { city: cf.city || "", region: cf.region || "", country: cf.country || "", timezone: cf.timezone || "",
           ip: request.headers.get("CF-Connecting-IP") || "" };
}

function allowedEmail(env, email) {
  const e = (email || "").toLowerCase().trim();
  const domains = (env.DOMAINS || "infinitestory.in").split(",").map((x) => x.trim().toLowerCase());
  const emails = (env.EMAILS || "rakschit@gmail.com").split(",").map((x) => x.trim().toLowerCase());
  return emails.includes(e) || (e.includes("@") && domains.includes(e.split("@")[1]));
}

async function isAdmin(request, env, path, body) {
  const h = request.headers.get("X-VB-Admin") || "";
  const [ts, pub, sig] = h.split(".");
  if (!ts || !pub || !sig) return false;
  const keys = (env.ADMIN_KEYS || "").split(",").map((x) => x.trim()).filter(Boolean);
  if (!keys.includes(pub)) return false;
  if (Math.abs(Date.now() / 1000 - Number(ts)) > 300) return false;       // replay window: 5 minutes
  const msg = `${request.method}\n${path}\n${ts}\n${await sha256hex(canon(body || {}))}`;
  return verifyEd25519(pub, msg, sig);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    let body = {};
    if (request.method === "POST") {
      try { body = await request.json(); } catch (e) { return json({ error: "bad json" }, 400); }
    }

    if (path === "/v1/health") return json({ ok: true });

    if (path === "/v1/request" && request.method === "POST") {
      const { sig, ...rest } = body;
      if (!allowedEmail(env, rest.email)) return json({ error: "Use an Infinite Story email address." }, 403);
      if (!(await verifyEd25519(rest.device_pub, canon(rest), sig))) return json({ error: "bad signature" }, 400);
      const id = rest.device_id;
      const old = JSON.parse((await env.ACCESS.get("req:" + id)) || "null");
      if (old && old.state === "approved") return json({ state: "approved" });
      const rec = { ...rest, state: "pending", requested_at: new Date().toISOString(), location: where(request) };
      await env.ACCESS.put("req:" + id, JSON.stringify(rec));
      return json({ state: "pending" });
    }

    if (path === "/v1/status" && request.method === "GET") {
      const id = url.searchParams.get("device_id") || "";
      const rec = JSON.parse((await env.ACCESS.get("req:" + id)) || "null");
      if (!rec) return json({ state: "none" });
      return json({ state: rec.state, grant: rec.state === "approved" ? rec.grant : undefined, email: rec.email });
    }

    if (path === "/v1/checkin" && request.method === "POST") {
      const id = body.device_id || "";
      const rec = JSON.parse((await env.ACCESS.get("req:" + id)) || "null");
      if (!rec) return json({ state: "unknown" }, 404);
      if (!(await verifyEd25519(rec.device_pub, `checkin|${id}|${body.ts}`, body.sig))) return json({ error: "bad signature" }, 400);
      if (rec.state === "revoked" || rec.state === "denied") return json({ state: "revoked" });
      const loc = where(request);
      rec.last_seen = new Date().toISOString();
      rec.last_location = loc;
      rec.app_version = body.app_version || rec.app_version;
      rec.os = body.os || rec.os;
      rec.history = [{ at: rec.last_seen, ...loc, version: rec.app_version }, ...(rec.history || [])].slice(0, 30);
      await env.ACCESS.put("req:" + id, JSON.stringify(rec));
      return json({ state: "ok", grant: rec.grant });
    }

    if (path === "/v1/admin/list" && request.method === "GET") {
      if (!(await isAdmin(request, env, path, {}))) return json({ error: "not admin" }, 403);
      const out = { requests: [], devices: [] };
      let cursor;
      do {
        const page = await env.ACCESS.list({ prefix: "req:", cursor });
        for (const k of page.keys) {
          const rec = JSON.parse((await env.ACCESS.get(k.name)) || "null");
          if (!rec) continue;
          const { grant, ...safe } = rec;
          (rec.state === "approved" || rec.state === "revoked" ? out.devices : out.requests).push(safe);
        }
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);
      return json(out);
    }

    if (path === "/v1/admin/decide" && request.method === "POST") {
      if (!(await isAdmin(request, env, path, body))) return json({ error: "not admin" }, 403);
      const rec = JSON.parse((await env.ACCESS.get("req:" + body.device_id)) || "null");
      if (!rec) return json({ error: "no such request" }, 404);
      if (body.decision === "approve") { rec.state = "approved"; rec.grant = body.grant; rec.approved_at = new Date().toISOString(); }
      else if (body.decision === "deny") { rec.state = "denied"; delete rec.grant; }
      else if (body.decision === "revoke") { rec.state = "revoked"; delete rec.grant; rec.revoked_at = new Date().toISOString(); }
      else return json({ error: "unknown decision" }, 400);
      await env.ACCESS.put("req:" + body.device_id, JSON.stringify(rec));
      return json({ ok: true, state: rec.state });
    }

    return json({ error: "not found" }, 404);
  },
};
