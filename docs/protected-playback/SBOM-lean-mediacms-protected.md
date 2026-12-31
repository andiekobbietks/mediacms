# Lean SBOM / size estimate (MediaCMS protected stack)

Generated: 2026-12-31 (local estimate). Method: `gh` CLI / GitHub API inspection only; **no repos cloned**. Sizes are estimates unless marked measured.

## Measured inputs (gh)

- `mediacms-io/mediacms` (main): diskUsage 70729 KB (~69 MB), license AGPL-3.0, primary Python. Source: `gh repo view mediacms-io/mediacms --json ...`
- MediaCMS Dockerfile pins: Python `3.13.16-slim-trixie`, Bento4 `Bento4-SDK-1-6-0-637.x86_64-unknown-linux.zip`, ffmpeg copied from `mediacms/mediacms:7.2.0` image, nginx/supervisor/celery/gunicorn/uwsgi.
- MediaCMS docker-compose: Postgres `postgres:17.2-alpine`, Redis `redis:alpine`.
- MediaCMS requirements (selected): Django 5.2.18, djangorestframework 3.18.3, celery 5.4.0, redis client, psycopg 3.2.4, Pillow 13.0.0, m3u8 6.0.0, yt-dlp 2026.8.19, cryptography >=41.
- MediaCMS frontend: `mediacms-frontend` 0.9.2 (React/TS/webpack; package.json inspected).

## SBOM (lean protected stack)

| Component | Role | Source / version (seen) | License (seen/expected) | Size estimate (local) |
|---|---|---|---|---|
| MediaCMS (fork) | CMS/app/API/UI | github.com/mediacms-io/mediacms main (~69 MB repo) | AGPL-3.0 | 69 MB source (measured) |
| Python runtime + venv | app runtime | Python 3.13.x | PSF | 100-250 MB |
| Python deps (venv) | Django/DRF/Celery/Pillow/crypto/etc. | requirements.txt pins above | mixed OSS | 400-900 MB |
| Node.js + frontend deps | build frontend | frontend/package.json (0.9.2) | mixed OSS | 300-800 MB (`node_modules`) |
| ffmpeg/ffprobe/qt-faststart | transcode/HLS packaging support | copied from mediacms image 7.2.0 (Dockerfile) | LGPL/GPL (ffmpeg build-dependent) | 80-150 MB |
| Bento4 SDK | MP4/HLS/CENC packaging tools | Bento4 SDK 1-6-0-637 | GPLv2/commercial (Bento4) | 20-40 MB |
| PostgreSQL | DB | postgres:17.2-alpine | PostgreSQL License | 50-200 MB data (empty dev) |
| Redis | queue/cache | redis:alpine | Redis license (check image tag terms) | <50 MB |
| Nginx | reverse proxy/static/HLS | Debian package in image | BSD-2 | 5-20 MB |
| HLS packager pipeline (real) | multi-bitrate HLS + key | ffmpeg + Bento4 (already above) | mixed | included above; transcodes add media-size x renditions |
| DRM license server (no paid EME) | key delivery/control | this repo's Worker AES-128 key gate (`edge-worker/`) or optional ClearKey service | project code / depends | <1 MB (scaffold) |
| Shaka Packager (optional) | CENC/ClearKey/HLS/DASH packaging | google/shaka-packager (not in MediaCMS Dockerfile) | Apache-2.0 | ~20-50 MB binary |
| Cloudflare Worker scaffold | token/key/entitlement/revocation | `C:\Users\Admin\mediacms-drm-archive\edge-worker\` | project code | <1 MB |
| Webcam guard prototype | BBB-style pre-session + guard | `C:\Users\Admin\mediacms-drm-archive\token_server.py` | project code | <5 MB |

## Total size estimate (lean local, no media)

| Scenario | Estimate | Notes |
|---|---:|---|
| Lean local dev (source + venv + node_modules + ffmpeg/bento4 + local DB/redis data) | 1.5-3.5 GB | no Docker images, no media |
| Docker local stack (images + volumes) | 3-6 GB | includes Postgres/Redis/app images/layers; no media |
| Add sample media + HLS renditions | + (media x 1.5-3x) | depends on ladder/retention |
| Full production host | 4-8 GB + media | OS, logs, backups, TLS certs, monitoring not included in app-only estimate |

## Notes / constraints
- "No paid Widevine/PlayReady/FairPlay" means no commercial DRM license server in this SBOM; use HLS AES-128 key gate / ClearKey only (not equivalent to commercial DRM).
- MediaCMS repo size is measured (69 MB). All other totals are estimates (not measured on this machine).
- Media files dominate disk; app/tooling is minor by comparison.
- AGPL-3.0 applies to MediaCMS fork/deployment obligations; review before public deployment.
