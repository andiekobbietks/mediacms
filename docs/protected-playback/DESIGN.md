# DRM-style video archive on MediaCMS

Design doc plus token prototype. Written 2026-12-31.
Sources: measured behaviour of Google Ads Transparency Centre
(observed in Chrome via CDP, 2026-12-31) and MediaCMS public docs/issues.

## 1. What Google Transparency Centre actually does (measured)

Observed on advertiser page AR18395380018650808321 (HOSTINGER operations UAB),
region GB, platform YouTube, format Video:

1. No direct video file URL in the page. Cards and detail previews are
   rendered inside sandboxed safeframe iframes
   (`tpc.googlesyndication.com/safeframe/.../container.html`,
   sandbox="allow-forms allow-same-origin allow-scripts", title
   "3rd party ad content").
2. Preview content loads from signed URLs:
   `displayads-formats.googleusercontent.com/ads/preview/content.js`
   with query params including `creativeId`, `assets` (gzip+base64 blob),
   `sig` (signature), `nonce`, `htmlParentId`, `responseCallback`.
3. Fetching a preview URL without the signature returns HTTP 400
   (measured). The signature is per-request and time-limited in effect.
4. The underlying YouTube video ID is embedded inside the preview script
   (measured: extracted for 40 GB creatives and 37 IT creatives).
5. The grey shell seen in screenshots was NOT Google blocking bots.
   Inside the iframe was a Chrome error page:
   "tpc.googlesyndication.com is blocked ... ERR_BLOCKED_BY_CLIENT".
   Cause: a client-side adblocker extension in the viewing browser.
   The preview script itself returned HTTP 200.
6. Data comes from internal RPC endpoints
   (`SearchService/SearchCreatives`, `LookupService/GetAdvertiserById`):
   roughly 50k ads for the domain, about 600 for GB/YouTube/Video.

Conclusion: Google's preview protection is signed, short-lived,
per-request URLs plus iframe isolation. It is anti-hotlinking and
anti-reuse, not full DRM. No CDM licence exchange (Widevine/FairPlay)
takes part in these previews.

## 2. MediaCMS baseline (verified from public docs)

- HLS adaptive streaming built in; transcoding profiles include
  h264, h265, vp9 at 144p to 1080p (mediacms-io/mediacms README).
- Publishing workflows: public, private, unlisted, custom.
  Role-based access control for categories and media.
- Embeds are iframe-based.
- `GLOBAL_LOGIN_REQUIRED = True` in `deploy/docker/local_settings.py`
  forces login for viewing (per upstream discussions #600, #1013).
- No built-in Widevine/FairPlay/PlayReady DRM was found in upstream
  docs or README as of 2026-12-31. DRM would be an add-on.
- Community pattern for embed whitelist (issue #1090): bypass global
  login for `/embed*` and `/media/*`, then check HTTP_REFERER hostname
  against an allowlist in the embed/media views. Upstream notes
  referer can be spoofed: deterrent only, not security.

## 3. Target architecture for your archive

Layers, weakest to strongest. Ship layers 1 to 3 first.

### Layer 1: Hide the files (MediaCMS native)
- Keep MediaCMS workflow `private` or `unlisted` for paid/restricted items.
- Serve playback only as HLS (or DASH) manifests and segments.
  Never link the source MP4/WebM in page HTML, JSON, or RSS.
- Disable or strip direct-download endpoints for restricted media.

### Layer 2: Signed expiring playback tokens (the Google trick, copied)
- A small token service mints a signed token per viewing session:
  claims `sub` (video id), `aud` (archive name), `iat`, `exp` (5 to 15 min),
  `jti` (random nonce), `org` (allowed embed origin host).
- Token format: JWT HS256 (header.payload.signature, base64url).
  Prototype in `token_server.py` uses only the Python standard library.
- The edge (nginx auth_request subrequest, or the prototype server)
  verifies signature, expiry, audience, video id, and Origin/Referer host
  before serving the manifest, each segment, and the preview poster.
- Segment URLs carry the same token or a derived one, so a copied
  manifest link dies with the token.
- Rotate the signing secret per deployment; keep minting behind an
  API key or your MediaCMS session so only your app can issue tokens.

### Layer 3: Sandboxed embed player
- Embed MediaCMS playback in an iframe with a restrictive sandbox
  (allow-scripts, allow-same-origin only where needed).
- Send `Referrer-Policy: strict-origin-when-cross-origin` and check
  Origin/Referer against the allowlist server-side (defence in depth;
  referer alone is spoofable, see upstream issue #1090).
- Hide share/download UI in the embed (upstream discussion #649 shows
  CSS/JS patches; treat as cosmetics, not protection).

### Layer 4 (optional): Real DRM
- Only if you need licence control (revocation, output protection):
  package with Shaka Packager (cenc/cbcs), serve DASH+HLS CMAF,
  and run a licence server (Widevine needs a Google licence agreement;
  PlayReady/FairPlay have their own onboarding; ClearKey AES-128 is the
  lightweight option that stops casual reuse but not determined copying).
- This is a separate project. It does not replace layers 1 to 3.

## 4. Threat model (honest limits)

- Signed tokens stop hotlinking, link sharing after expiry, and casual
  right-click saving. They do not stop a determined viewer recording
  the screen or extracting segments during a valid viewing session.
- Referer/Origin checks stop other websites embedding you, not a user
  with a modified client (headers are spoofable).
- Iframe sandbox stops the embedding page reaching into the player
  easily; it does not stop network capture by the viewer.
- Real DRM (layer 4) raises the bar to CDM-bounded extraction, at
  licence-server cost and device-support limits.

## 5. Prototype in this folder

- `token_server.py`: stdlib-only token issuer + protected media server.
  Routes: `POST /api/token`, `GET /play/<id>?token=...`,
  `GET /media/<id>?token=...`, `GET /health`.
- `test_tokens.py`: self-test. Mints tokens and asserts: valid token
  plays and serves bytes; missing, tampered, expired, wrong-origin and
  wrong-API-key requests are rejected.
- Run: `python test_tokens.py`
- Demo asset: point `MEDIA_DIR` at a folder of your files (the test
  harness copies one downloaded ad there as the protected asset).

## 6. Wiring into a real MediaCMS install

1. Install MediaCMS (Docker), set `PORTAL_WORKFLOW = "private"` for
   restricted items and `GLOBAL_LOGIN_REQUIRED = True` if the whole
   archive is members-only.
2. Put nginx in front. Add an `auth_request` subrequest to the token
   verifier for `/hls/` and `/media/` locations so every segment
   request is checked, not just the first.
3. MediaCMS embed pages call your token service (server-side, with the
   API key) using the viewer's session, then render the player with a
   short-lived token for that video id and embed origin.
4. Log token use (jti) for audit and possible revocation lists.
5. Optional layer 4: repackage restricted items to encrypted HLS/DASH
   and add a licence endpoint; player becomes dash.js or Shaka Player
   with DRM config per device class.

## 7. What was deliberately not copied

- Google's opaque signed `assets` blob and safeframe runtime: you do
  not need a 152KB obfuscated preview script. A verifiable JWT plus
  edge checks gives the same practical protection with auditable code.
- Blocking based on bot detection: the grey-shell incident showed the
  failure mode is client-side extensions, not servers. Test with a
  stock browser profile before blaming the server.
