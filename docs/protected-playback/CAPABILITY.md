# Watch Session Capability

A proctored watch session for the MediaCMS archive prototype:
BigBlueButton-style pre-session camera setup, then token-gated
playback with an on-device guard. Pause-and-ask only. Never proof.
No camera frames or audio ever leave the viewer's device; only
boolean session events are logged.

## Flow

1. **Mint** — your app calls `POST /api/token` with the API key and
   receives a signed JWT (video id, audience, expiry, nonce, allowed
   embed origin). See `capability.yaml` for the schema.
2. **Pre-session** — viewer presses play. The BBB-style setup modal
   opens first: permission pre-check, finding webcams, live preview,
   camera dropdown, profile dropdown (low/medium/high), brightness
   slider, distinct error states (denied / busy / not found /
   unsupported). “Continue without camera” is always available.
3. **Watch session** — “Start guard and play” reuses the preview
   stream (one permission prompt) and starts playback. The guard
   pauses playback and asks when it sees, sustained:
   - a cell phone in frame (COCO-SSD, score >= 0.55)
   - no face, or more than one person
   - talking: mic level loud **and** lip movement together
   Tab-hidden and window-blur also pause. One tap on Resume clears
   the pause with a 15-second cooldown; the viewer is never accused.
4. **Session log** — events (`presession_opened`, `guard_skipped`,
   `watch_session_started`, `violation_phone`, `violation_face`,
   `violation_talking`, `guard_resumed_by_user`) append to
   `watch_sessions.jsonl` keyed by session id and token nonce.
   No frames, no audio, no biometrics are stored.

## Run it

```powershell
cd C:\Users\Admin\mediacms-drm-archive
$env:API_KEY = "change-me"
$env:SECRET = "change-me-too"
python token_server.py
python test_tokens.py        # token + media checks
python test_watch_session.py # events endpoint checks
```

Mint a token and open the play link:

```powershell
curl.exe -H "X-API-Key: change-me" -H "Content-Type: application/json" `
  -d "{\"video_id\":\"HQ1A2qVLTn4\"}" http://127.0.0.1:8791/api/token
```

## Watermark / pause cover (speed bump)

- A moving on-video watermark shows the session identity (`nb_user` when present, plus token `jti`) so a leak is attributable. It stays above the video (including fullscreen of the player wrapper) and becomes more visible when the guard pauses playback.
- On guard pause, tab-hide, or window blur the video is blurred + greyscaled (`blur(24px) grayscale(1)`) so the paused frame is not clean capture material. The recorder may still be running; the captured frames are degraded/paused, not the act of recording.

## Edge Worker scaffold (no paid DRM)

See `C:\Users\Admin\mediacms-drm-archive\edge-worker\` for a Cloudflare Worker scaffold (R2 + D1 + KV) that token-gates HLS playlists/segments/keys, enforces entitlement + revocation, and supports NetBird managed identity. It uses HLS AES-128 key gating (no Widevine/FairPlay/PlayReady).

## Managed mode (NetBird / VPN perimeter)

Set `MANAGED_MODE=1` on the token service. Minting then requires an
`X-Netbird-User` header injected by a trusted reverse proxy after
NetBird OIDC enrolment; the minted token carries that identity as the
`nb_user` claim and session events log it. The token service and media
origin should sit behind the WireGuard/NetBird boundary so unenrolled
devices cannot route to them at all, and a revoked peer loses access
at the network layer. This makes device enrolment real (cryptographic
peer keys, IdP login) instead of the spoofable PWA-install claim.

This still does not stop on-device capture: OBS, phone filming and
OS screenshots happen after decryption on the enrolled device. Managed
CEF/native monitoring is the only layer that can see native recorder
apps, and nothing technical stops a phone pointed at the screen.

## Limits (same as DESIGN.md, restated for this capability)

- Cannot detect OBS or other native recorders: outside the browser.
- Cannot detect a phone filming the screen reliably; pause-and-ask
  is a speed bump, and phone-shaped objects false-positive often.
- Cannot detect a phone recording its own screen in a PWA.
- This is not DRM. For encrypted segments see DESIGN.md layer 4.
- Webcam processing is biometric-adjacent: keep it on-device,
  ephemeral, and consent-based. Store only event booleans.

## Files

- `token_server.py` — token mint/verify, protected media, player page
  with BBB-style pre-session and guard, events endpoint
- `capability.yaml` — machine-readable capability manifest
- `DESIGN.md` — full design: Google Transparency measurements,
  MediaCMS mapping, threat model
- `test_tokens.py`, `test_watch_session.py` — self-tests
