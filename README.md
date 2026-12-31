# MediaCMS (fork) — Protected Playback / Watch-Session ADRs

Fork of [`mediacms-io/mediacms`](https://github.com/mediacms-io/mediacms) (AGPL-3.0). This README records architecture decisions (ADRs) from the protected-playback design/prototype chat (2026-12-31). It is documentation of decisions and a local prototype/scaffold, not a full MediaCMS integration.

## Status (measured)

- Prototype/scaffold built locally in `mediacms-drm-archive` (not merged into this fork’s app code).
- Existing prototype tests passing at time of writing: `test_tokens.py` 9/9, `test_watch_session.py` 6/6, `test_managed.py` 5/5, player JS `node --check` OK.
- SemVer: prototype capability `0.1.0`; edge-worker scaffold `0.1.0` (SemVer `0.y.z` = initial development, not stable 1.0).

## ADR-001 — Protection model: signed tokens + sandboxed playback (deterrent)

- **Status:** Accepted (prototype)
- **Decision:** Use the Google Ads Transparency-style pattern: signed expiring JWT tokens + protected media endpoint + sandboxed player page. No direct public file URL.
- **Why:** Simple, self-hosted, works with MediaCMS-style media serving; raises casual-sharing/link-leak friction.
- **Limits:** Deterrent, not Widevine DRM. A determined user can still capture after playback starts.

## ADR-002 — No biometric fingerprint identity; on-device guard only

- **Status:** Accepted
- **Decision:** Do not use fingerprint biometrics. Use hands-free enrollment/continuity baseline and on-device webcam/mic signals only.
- **Why:** 720p webcam (~0.5mm/pixel) is not suitable for ridge-level fingerprint identity (judgement grounded in camera/biometric constraints). Biometric-adjacent data requires consent and minimal handling.
- **Guard signals (prototype):** COCO-SSD `cell phone` >=0.55 sustained ~2s; person count != 1; talking = mic RMS >0.08 >=1.2s AND MediaPipe FaceLandmarker mouth-aspect variance >0.035; tab hidden/window blur => pause.
- **Policy:** Pause-and-ask only. Never “cheating detected”, never hard block. Loud sound alone does not trigger.
- **Privacy:** No frames/audio uploaded. Store booleans/events only.

## ADR-003 — BBB-style pre-session camera setup before playback

- **Status:** Accepted (prototype)
- **Decision:** Reimplement BigBlueButton’s camera-join flow as a clean-room pre-session modal (React/GPL BBB inspected for flow only; no code copied).
- **Flow:** permission pre-check -> enumerate devices -> camera/profile dropdown -> live preview/brightness -> Start guard reuses preview stream (one prompt) -> Continue without camera escape hatch -> remember device/profile in localStorage.
- **Reference inspected:** `bigbluebutton/bigbluebutton` (v4.0.x-develop) video-preview hooks/service commits.

## ADR-004 — PWA install gate is UX/policy, not security

- **Status:** Accepted (prototype)
- **Decision:** Add PWA manifest/service worker/install prompt and gate playback behind standalone install UX for mobile.
- **Why:** Product friction / “app” expectation; helps normal users.
- **Limits (important):** Spoofable. Standalone detection (`display-mode: standalone`, `navigator.standalone`, `appinstalled`) is client-side; headers are forgeable. Real control is server-side entitlement/token checks.
- **iOS:** no programmatic install prompt; show Share -> Add to Home Screen steps and help video. Demo bypass exists in prototype; production should use watermarked preview tier, not hard lockout.

## ADR-005 — Managed identity via NetBird/VPN perimeter (real enrolment)

- **Status:** Accepted (prototype)
- **Decision:** Support `MANAGED_MODE=1`: mint requires trusted `X-Netbird-User` header injected by reverse proxy after NetBird OIDC enrolment; token carries `nb_user`; events log it.
- **Why:** Real device/user enrolment and revocation (WireGuard peer keys + IdP identity) beats spoofable PWA claims.
- **Network rule:** Token/media origin sits behind VPN/NetBird boundary; unenrolled devices cannot route to it; revoked peer loses access at network layer.
- **Limits:** Does not stop on-device capture (OBS/phone). VPN protects access, not the screen.
- **Caveat:** Algo shared-exit-IP is not per-user identity; NetBird per-peer identity/policy is the stronger fit.

## ADR-006 — Pause/blur cover + moving watermark (speed bump + attribution)

- **Status:** Accepted (prototype)
- **Decision:** On guard trigger/tab hidden/window blur, pause and apply blur+greyscale (`blur(24px) grayscale(1)`) to video; show moving watermark overlay (`nb_user` when present + token `jti`).
- **Why:** Degrades paused-frame capture and makes leaked frames attributable.
- **Limits:** Recorder can keep running; blur degrades frames but does not stop recording. Phone filming still works. Burn-in watermark is stronger for attribution across players.

## ADR-007 — HLS (`m3u8`) + signed key gate; no paid DRM

- **Status:** Accepted (direction)
- **Decision:** Prefer HLS for delivery. Minimum: token-gate playlist and every segment/key. Better: HLS AES-128 (or SAMPLE-AES) with signed short-lived key endpoint. No paid Widevine/PlayReady/FairPlay.
- **Why:** Works on all phones/players; edge-first; no licence fees.
- **Limits:** “Almost DRM”, not commercial DRM. No guaranteed OBS-black capture. Determined users can extract keys/record.
- **Player:** Shaka Player or Video.js+hls.js/VHS acceptable; Shaka useful if EME/ClearKey experiments needed (ClearKey free but weak).

## ADR-008 — Edge-first Cloudflare primitives (scaffold)

- **Status:** Accepted (scaffold)
- **Decision:** Build a Cloudflare Worker scaffold with R2 private media, D1 entitlements/sessions/audit, KV revocation cache, JWT mint/verify, token-gated `/key` and `/media/*`.
- **VibeSDK primitives reviewed (official cloudflare/vibesdk git history):** scoped short-TTL claims-only preview token; revocation by version epoch (bump version, reject stale tokens); per-token edge rate limit keyed by token hash; cookie-or-token auth with token stripped before forwarding; block internal/control-plane ports; cache manifest with LRU+TTL; no-store for key/token responses; secret/revocation hygiene.
- **Next patch candidates:** add previewVersion-style revocation + per-token-hash rate limit + strip token on origin fetch.

## ADR-009 — Suno provenance / rights traces (inspection finding)

- **Status:** Recorded (evidence from opencode.db session `ses_d601898dbffddsmflTk8LJz8e3`)
- **Finding:** Original Suno `.mpeg` (MP3/ID3v2.4) contained title/artist/WOAS Suno URL/TXXX+COMM comments with song UUID+timestamps/USLT lyrics/APIC cover and a signed C2PA content-credentials manifest (`GEOB`, `application/c2pa`) indicating `trainedAlgorithmicMedia`, Suno v6 provenance, soft-binding fingerprint, hash-bound manifest, signed by Suno cert chain.
- **Conversion impact:** MP4 conversion dropped Suno/C2PA/UUID traces; MP3 remux kept some tags but lost C2PA/WOAS/APIC/precise COMM.
- **Decision:** Keep original files as provenance masters; treat C2PA/metadata as provenance evidence, not access control. Do not copy hash-bound C2PA into re-encoded outputs expecting validation.

## ADR-010 — “Black screen on recording” is protected-surface DRM, not OBS detection

- **Status:** Accepted (threat-model clarification)
- **Decision:** Do not claim OBS/native recorder detection from web.
- **Reality:** Banking/WhatsApp black capture uses OS protected surfaces (`FLAG_SECURE` / protected rendering). Web black capture happens when EME DRM/protected media path is enforced by browser/OS/GPU. Normal web JS cannot reliably detect OBS.
- **Implication:** Without paid/commercial EME DRM, use speed bumps (tokens, entitlement, VPN, guard, blur, watermark). With real DRM, capture blocking is possible on supported devices but still not absolute (phone camera, leaks vary).

## Threat model (finite surfaces)

| Actor | Can win by | Mitigation |
|---|---|---|
| Enrolled-but-malicious viewer | OBS/HDMI/phone capture after playback | watermark + revocation/audit; DRM for high value |
| Client tamperer | disable JS/guard, spoof install | server-side token/entitlement/VPN checks |
| Link sharer | forward live token | short TTL, origin/aud checks, identity binding |
| Camera-evasion recorder | record outside webcam view / stay quiet | watermark, managed monitoring, CEF/SEB for exams |
| Insider/admin | copy source media | storage IAM, audit, watermark masters |

## Local prototype paths (this chat)

- `C:\Users\Admin\mediacms-drm-archive\token_server.py` — token-gated player/server, BBB-style setup, guard, PWA, managed mode.
- `C:\Users\Admin\mediacms-drm-archive\edge-worker\` — Cloudflare Worker scaffold (R2/D1/KV, AES-128 key gate).
- `C:\Users\Admin\mediacms-drm-archive\CAPABILITY.md` — capability doc.
- `C:\Users\Admin\mediacms-drm-archive\DESIGN.md` — design notes.
- `C:\Users\Admin\mediacms-drm-archive\SBOM-lean-mediacms-protected.md` — lean SBOM/size estimate.

## Evidence / verification vocabulary

Use: verified (read/run), measured (computed), inferred (reasoned), not found (searched), absent (proved by exhaustion), unknown (not checked). Do not claim “blocked recording” unless real DRM/protected-surface behaviour is measured on target devices.
