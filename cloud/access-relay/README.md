# VERBATIM access relay

A tiny Cloudflare Worker (free plan) that passes access requests to the admin and records check-ins
(who, which computer, app version, approximate city/country). It cannot approve anyone: approvals are
signed on the admin's computer and every VERBATIM verifies them.

## One-time setup (about 10 minutes)
1. Create a free account at dash.cloudflare.com.
2. Workers & Pages › KV › Create namespace "verbatim-access".
3. Workers & Pages › Create › Worker › name "verbatim-access" › Deploy, then Edit code: paste worker.js, Deploy.
4. Worker › Settings › Bindings › Add › KV namespace: variable name `ACCESS`, namespace "verbatim-access".
5. Worker › Settings › Variables: `ADMIN_KEYS` = the admin public key VERBATIM shows on the admin computer
   (Settings › Team access › Set up this computer as admin); optionally `DOMAINS`, `EMAILS`.
6. Copy the worker URL (https://verbatim-access.<you>.workers.dev) — it goes into the build
   (assets/access.json → "relay").

(Or with the CLI: `npx wrangler kv namespace create ACCESS`, put the id in wrangler.toml, `npx wrangler deploy`.)
