# Illumoria License Server

Cloudflare Worker + KV (free tier). Live: https://illumoria-license.ko1649101.workers.dev

Endpoints:
- `POST /activate {key, ip}` — first activation IP-locks the key
- `POST /verify {key, ip}` — daily check from manager cron
- `POST /admin/keys {days, note, ip_lock?}` (Bearer ADMIN_SECRET) — generate `ILLU-XXXX-XXXX-XXXX-XXXX`, optional IP pre-lock (activate from other IP rejected)
- `GET /admin/keys` (Bearer) — list (hash prefix only, keys stored hashed)
- `POST /admin/check {key}` (Bearer) — status/expiry/IP lock/activated IP
- `POST /admin/revoke {key}` (Bearer)

Secrets (`ADMIN_SECRET`, `HMAC_SECRET`) live only as Worker secrets — never commit them.
Responses are HMAC-SHA256 signed with `HMAC_SECRET`.
Deploy: upload `worker.js` with KV binding `LICENSES` + the two secrets.
