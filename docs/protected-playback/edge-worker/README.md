# MediaCMS Edge DRM Scaffold (no paid DRM)

Cloudflare Worker scaffold for token-gated HLS delivery with entitlement/revocation. Built for the "edge-first, no paid Widevine/FairPlay/PlayReady" path.

## What this is
- Control layer: signed JWT playback tokens, D1 entitlements, D1/KV revocation, audit events.
- Delivery layer: private R2 objects served only through Worker after token + entitlement + revocation checks.
- "Almost DRM": HLS AES-128 key endpoint (`/key/:videoId`) returns a 16-byte key only for a valid token. No paid EME licence servers.
- Player: demo page uses `hls.js`. Shaka Player can be swapped in (good for EME/Clear Key experiments), but Clear Key is not strong DRM.

## What this is not
- Not Widevine/FairPlay/PlayReady. No guaranteed OBS/screen-record black output.
- Not a stop for phone filming or a determined user who extracts keys/records playback.
- Burn-in watermarking and the existing webcam guard are the attribution/speed-bump layers.

## Files
- `src/worker.js` - Worker routes (mint/entitle/revoke/key/media/play/health)
- `schema.sql` - D1 schema
- `wrangler.toml` - bindings/vars
- `package.json` - wrangler scripts

## Routes
- `GET /health`
- `POST /api/entitle` (admin `X-API-Key`) - upsert entitlement
- `POST /api/revoke` (admin `X-API-Key`) - revoke jti and/or subject
- `POST /api/token` (admin `X-API-Key`) - mint short-lived playback token after entitlement check
- `GET /play/:videoId?token=...` - demo player page
- `GET /key/:videoId?token=...` - AES-128 key bytes (token-gated)
- `GET /media/:videoId/<path>?token=...` - R2-backed HLS manifest/segment (token-gated)

## Managed mode (NetBird)
Set `MANAGED_MODE="1"`. Mint requires `X-Netbird-User` injected by a trusted reverse proxy behind the NetBird/VPN boundary. The token carries `nb_user`; revocation can target user or jti.

## Local setup (scaffold)
```powershell
cd C:\Users\Admin\mediacms-drm-archive\edge-worker
npm install
npx wrangler d1 execute mediacms_drm --local --file=./schema.sql
npx wrangler dev
```

Create resources before deploy (names must match `wrangler.toml`):
```powershell
npx wrangler d1 create mediacms_drm
npx wrangler kv namespace create KV
npx wrangler r2 bucket create mediacms-media
```

## Demo flow
1. Entitle a subject:
```powershell
curl.exe -X POST http://127.0.0.1:8787/api/entitle -H "X-API-Key: demo-api-key-change-me" -H "Content-Type: application/json" -d "{\"subject\":\"alice@example\",\"video_id\":\"demo\",\"status\":\"active\"}"
```
2. Mint token:
```powershell
curl.exe -X POST http://127.0.0.1:8787/api/token -H "X-API-Key: demo-api-key-change-me" -H "Content-Type: application/json" -d "{\"subject\":\"alice@example\",\"video_id\":\"demo\",\"ttl_seconds\":600,\"origin_host\":\"127.0.0.1:8787\"}"
```
3. Put HLS objects in R2 under `demo/index.m3u8` and `demo/*.ts` (or `.m4s`). The playlist should reference key URI `/key/demo?token=<token>` or be rewritten to include token.
4. Open `http://127.0.0.1:8787/play/demo?token=<token>`.

## Production notes
- Replace `JWT_SECRET`, `API_KEY`, `DEMO_KEY_HEX`; use per-video/per-session keys.
- Put origin behind trusted proxy; strip client-supplied `X-Netbird-User`.
- Bind token to device/seat; enforce seat limits.
- Add signed short TTL, rate limits, and watermarking (burn-in for attribution).
- Use C2PA/original masters for provenance; do not treat metadata as access control.
