/**
 * MediaCMS edge DRM scaffold (no paid Widevine/FairPlay/PlayReady).
 * Primitives: Worker + D1 + KV + R2, signed JWT, HLS AES-128 key gate.
 * Control/attribution layer only; not Hollywood DRM.
 */

const json = (status, body) => new Response(JSON.stringify(body), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

function b64urlEncodeBytes(bytes) {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}
function b64urlEncodeJson(obj) {
  return b64urlEncodeBytes(new TextEncoder().encode(JSON.stringify(obj)));
}
function b64urlDecodeToBytes(str) {
  const pad = str.length % 4 === 0 ? "" : "=".repeat(4 - (str.length % 4));
  const bin = atob(str.replace(/-/g, "+").replace(/_/g, "/") + pad);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}
function b64urlDecodeJson(str) {
  return JSON.parse(new TextDecoder().decode(b64urlDecodeToBytes(str)));
}
function hexToBytes(hex) {
  const clean = (hex || "").trim().toLowerCase();
  if (!/^[0-9a-f]{32}$/.test(clean)) throw new Error("DEMO_KEY_HEX must be 32 hex chars (16 bytes)");
  return Uint8Array.from(clean.match(/../g).map((x) => parseInt(x, 16)));
}
async function hmacSign(secret, data) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data));
  return b64urlEncodeBytes(new Uint8Array(sig));
}
async function makeToken(env, claims) {
  const header = { alg: "HS256", typ: "JWT" };
  const body = b64urlEncodeJson(header) + "." + b64urlEncodeJson(claims);
  return body + "." + await hmacSign(env.JWT_SECRET, body);
}
async function verifyToken(env, token) {
  if (!token || token.split(".").length !== 3) throw new Error("malformed token");
  const [h, p, s] = token.split(".");
  const expected = await hmacSign(env.JWT_SECRET, h + "." + p);
  if (s !== expected) throw new Error("bad signature");
  const claims = b64urlDecodeJson(p);
  const now = Math.floor(Date.now() / 1000);
  if (claims.aud !== env.AUDIENCE) throw new Error("bad audience");
  if ((claims.exp || 0) <= now) throw new Error("expired");
  if ((claims.iat || 0) > now + 30) throw new Error("issued in future");
  return claims;
}
function getToken(req, url) {
  return url.searchParams.get("token") || (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "") || "";
}
async function audit(env, event) {
  try {
    await env.DB.prepare("INSERT INTO audit_events (ts, subject, video_id, jti, event_type, detail) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(Math.floor(Date.now() / 1000), event.subject || null, event.video_id || null, event.jti || null, event.event_type, event.detail || null).run();
  } catch (_) { /* do not break playback on audit failure */ }
}
async function isRevoked(env, claims) {
  if (await env.KV.get("revoked:jti:" + claims.jti)) return "token revoked";
  if (claims.nb_user && await env.KV.get("revoked:user:" + claims.nb_user)) return "user revoked";
  const row = await env.DB.prepare("SELECT reason FROM revoked_tokens WHERE jti = ?").bind(claims.jti).first();
  return row ? (row.reason || "token revoked") : null;
}
async function entitlementAllows(env, subject, videoId) {
  const now = Math.floor(Date.now() / 1000);
  const row = await env.DB.prepare(
    `SELECT status, expires_at FROM entitlements WHERE subject = ? AND (video_id = ? OR video_id = '*')
     ORDER BY CASE WHEN video_id = ? THEN 0 ELSE 1 END LIMIT 1`
  ).bind(subject, videoId, videoId).first();
  if (!row) return { ok: false, reason: "no entitlement" };
  if (row.status !== "active") return { ok: false, reason: "entitlement " + row.status };
  if (row.expires_at && row.expires_at <= now) return { ok: false, reason: "entitlement expired" };
  return { ok: true };
}
async function requireMediaAuth(req, env, url, videoId) {
  const token = getToken(req, url);
  if (!token) return { ok: false, status: 403, error: "missing token" };
  let claims;
  try { claims = await verifyToken(env, token); } catch (e) { return { ok: false, status: 403, error: String(e.message || e) }; }
  if (claims.sub !== videoId) return { ok: false, status: 403, error: "token video mismatch" };
  const revoked = await isRevoked(env, claims);
  if (revoked) return { ok: false, status: 403, error: revoked };
  const origin = new URL(req.url).host;
  if (claims.org && claims.org !== origin) return { ok: false, status: 403, error: "origin mismatch" };
  return { ok: true, claims, token };
}

async function handleMint(req, env) {
  if (req.method !== "POST") return json(405, { error: "method not allowed" });
  if (req.headers.get("x-api-key") !== env.API_KEY) return json(401, { error: "unauthorized" });
  let body; try { body = await req.json(); } catch { return json(400, { error: "invalid JSON" }); }
  const videoId = String(body.video_id || "").trim();
  if (!videoId) return json(400, { error: "video_id required" });
  const managed = String(env.MANAGED_MODE) === "1";
  const nbUser = (req.headers.get("x-netbird-user") || "").trim(); // trusted proxy only
  if (managed && !nbUser) return json(403, { error: "managed identity required" });
  const subject = String(body.subject || nbUser || "anonymous").trim();
  const ent = await entitlementAllows(env, subject, videoId);
  if (!ent.ok) {
    await audit(env, { subject, video_id: videoId, event_type: "mint_denied", detail: ent.reason });
    return json(403, { error: ent.reason });
  }
  const now = Math.floor(Date.now() / 1000);
  const ttl = Math.max(60, Math.min(3600, Number(body.ttl_seconds || 600)));
  const claims = { sub: videoId, aud: env.AUDIENCE, iat: now, exp: now + ttl, jti: crypto.randomUUID().replace(/-/g, "").slice(0, 16), org: String(body.origin_host || ""), subject };
  if (nbUser) claims.nb_user = nbUser;
  if (body.device_id) claims.device_id = String(body.device_id).slice(0, 128);
  const token = await makeToken(env, claims);
  await env.DB.prepare("INSERT INTO sessions (jti, subject, video_id, device_id, issued_at, expires_at, ip_hash, user_agent) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
    .bind(claims.jti, subject, videoId, claims.device_id || null, now, claims.exp, null, (req.headers.get("user-agent") || "").slice(0, 256)).run();
  await audit(env, { subject, video_id: videoId, jti: claims.jti, event_type: "mint_ok", detail: nbUser ? "managed" : "unmanaged" });
  return json(200, { token, expires_in: ttl, video_id: videoId, subject, managed });
}

async function handleEntitle(req, env) {
  if (req.method !== "POST") return json(405, { error: "method not allowed" });
  if (req.headers.get("x-api-key") !== env.API_KEY) return json(401, { error: "unauthorized" });
  const body = await req.json();
  const subject = String(body.subject || "").trim();
  const videoId = String(body.video_id || "*").trim();
  if (!subject) return json(400, { error: "subject required" });
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare(`INSERT INTO entitlements (subject, video_id, status, seat_limit, expires_at, created_at, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(subject, video_id) DO UPDATE SET status=excluded.status, seat_limit=excluded.seat_limit, expires_at=excluded.expires_at, updated_at=excluded.updated_at`)
    .bind(subject, videoId, String(body.status || "active"), Number(body.seat_limit || 1), body.expires_at || null, now, now).run();
  await audit(env, { subject, video_id: videoId, event_type: "entitle", detail: String(body.status || "active") });
  return json(200, { ok: true, subject, video_id: videoId });
}

async function handleRevoke(req, env) {
  if (req.method !== "POST") return json(405, { error: "method not allowed" });
  if (req.headers.get("x-api-key") !== env.API_KEY) return json(401, { error: "unauthorized" });
  const body = await req.json();
  const now = Math.floor(Date.now() / 1000);
  if (body.jti) {
    await env.DB.prepare("INSERT OR REPLACE INTO revoked_tokens (jti, subject, video_id, reason, revoked_at) VALUES (?, ?, ?, ?, ?)")
      .bind(String(body.jti), body.subject || null, body.video_id || null, body.reason || "revoked", now).run();
    await env.KV.put("revoked:jti:" + String(body.jti), body.reason || "revoked", { expirationTtl: 86400 * 30 });
  }
  if (body.subject) {
    await env.KV.put("revoked:user:" + String(body.subject), body.reason || "revoked", { expirationTtl: 86400 * 30 });
  }
  await audit(env, { subject: body.subject || null, video_id: body.video_id || null, jti: body.jti || null, event_type: "revoke", detail: body.reason || "revoked" });
  return json(200, { ok: true });
}

async function handleKey(req, env, url, videoId) {
  const auth = await requireMediaAuth(req, env, url, videoId);
  if (!auth.ok) return json(auth.status, { error: auth.error });
  // DEMO: one static key from env. Production: per-video/per-session key in KMS/R2/DO, rotated.
  const key = hexToBytes(env.DEMO_KEY_HEX);
  await audit(env, { subject: auth.claims.subject || null, video_id: videoId, jti: auth.claims.jti, event_type: "key_served", detail: "" });
  return new Response(key, { status: 200, headers: { "content-type": "application/octet-stream", "cache-control": "no-store" } });
}

async function handleMedia(req, env, url, videoId, objectPath) {
  const auth = await requireMediaAuth(req, env, url, videoId);
  if (!auth.ok) return json(auth.status, { error: auth.error });
  const key = `${videoId}/${objectPath}`;
  const obj = await env.MEDIA.get(key);
  if (!obj) return json(404, { error: "not found", key });
  const ct = objectPath.endsWith(".m3u8") ? "application/vnd.apple.mpegurl"
    : objectPath.endsWith(".ts") ? "video/mp2t"
    : objectPath.endsWith(".m4s") ? "video/iso.segment"
    : objectPath.endsWith(".mp4") ? "video/mp4"
    : "application/octet-stream";
  return new Response(obj.body, { status: 200, headers: { "content-type": ct, "cache-control": "no-store" } });
}

function playPage(videoId, token) {
  // Shaka can be swapped in for EME/ClearKey experiments; hls.js used here for AES-128 HLS.
  return new Response(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Protected HLS player</title>
<style>body{font-family:system-ui,sans-serif;background:#111;color:#eee;margin:16px}video{width:min(960px,94vw);background:#000;border-radius:8px}</style>
<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js"></script></head>
<body>
<h1>Protected HLS: ${videoId}</h1>
<p id="state">Loading...</p>
<video id="v" controls playsinline></video>
<script>
const videoId=${JSON.stringify(videoId)}; const token=${JSON.stringify(token)};
const src='/media/'+encodeURIComponent(videoId)+'/index.m3u8?token='+encodeURIComponent(token);
const v=document.getElementById('v'); const st=document.getElementById('state');
if (window.Hls && Hls.isSupported()) {
  const hls=new Hls({lowLatencyMode:false});
  hls.loadSource(src); hls.attachMedia(v);
  hls.on(Hls.Events.MANIFEST_PARSED,()=>{st.textContent='Ready (HLS.js).';});
  hls.on(Hls.Events.ERROR,(_,d)=>{st.textContent='HLS error: '+d.type+'/'+(d.details||'');});
} else if (v.canPlayType('application/vnd.apple.mpegurl')) { v.src=src; st.textContent='Ready (native HLS).'; }
else { st.textContent='HLS not supported in this browser.'; }
</script></body></html>`, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const p = url.pathname;
    if (p === "/health") return json(200, { ok: true, managed_mode: String(env.MANAGED_MODE) === "1", drm: "none-paid (HLS AES-128 token gate)" });
    if (p === "/api/token") return handleMint(req, env);
    if (p === "/api/entitle") return handleEntitle(req, env);
    if (p === "/api/revoke") return handleRevoke(req, env);

    const play = p.match(/^\/play\/([^/]+)$/);
    if (play) return playPage(decodeURIComponent(play[1]), getToken(req, url));

    const key = p.match(/^\/key\/([^/]+)$/);
    if (key) return handleKey(req, env, url, decodeURIComponent(key[1]));

    const media = p.match(/^\/media\/([^/]+)\/(.+)$/);
    if (media) return handleMedia(req, env, url, decodeURIComponent(media[1]), decodeURIComponent(media[2]));

    return json(404, { error: "not found" });
  },
};
