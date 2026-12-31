"""Signed-token protected media server (stdlib only).

Prototype of the Google Transparency pattern for a MediaCMS archive:
no direct file access without a short-lived signed token.
Run tests:  python test_tokens.py
Run server: python token_server.py   (env: MEDIA_DIR, API_KEY, SECRET, PORT)
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = os.environ.get("SECRET", "change-me-in-production").encode()
API_KEY = os.environ.get("API_KEY", "demo-api-key-change-me")
MEDIA_DIR = os.environ.get(
    "MEDIA_DIR", r"C:\Users\Admin\AppData\Local\Temp\opencode\hostinger-ads"
)
AUDIENCE = "mediacms-archive"
PORT = int(os.environ.get("PORT", "8791"))
MANAGED_MODE = os.environ.get("MANAGED_MODE", "0") == "1"
SESSION_LOG = os.environ.get(
    "SESSION_LOG",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "watch_sessions.jsonl"),
)


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(video_id: str, ttl_seconds: int = 600, origin_host: str = "",
               now: int | None = None, nb_user: str = "") -> str:
    now = int(time.time()) if now is None else now
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": video_id,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_hex(8),
        "org": origin_host,
    }
    if nb_user:
        payload["nb_user"] = nb_user
    signing = f"{b64url(json.dumps(header).encode())}.{b64url(json.dumps(payload).encode())}"
    sig = hmac.new(SECRET, signing.encode(), hashlib.sha256).digest()
    return f"{signing}.{b64url(sig)}"


def verify_token(token: str, video_id: str, origin_host: str, now: int | None = None):
    """Return (ok, reason). Checks signature, expiry, audience, subject, origin."""
    now = int(time.time()) if now is None else now
    try:
        h, p, s = token.split(".")
        expected = hmac.new(SECRET, f"{h}.{p}".encode(), hashlib.sha256).digest()
        given = b64url_decode(s)
        if not hmac.compare_digest(expected, given):
            return False, "bad signature"
        payload = json.loads(b64url_decode(p))
    except Exception:
        return False, "malformed token"
    if payload.get("aud") != AUDIENCE:
        return False, "wrong audience"
    if int(payload.get("exp", 0)) <= now:
        return False, "expired"
    if payload.get("sub") != video_id:
        return False, "wrong video"
    allowed_org = payload.get("org", "")
    if allowed_org and origin_host != allowed_org:
        return False, "origin not allowed"
    return True, "ok"


def request_origin_host(headers) -> str:
    for name in ("Origin", "Referer"):
        val = headers.get(name, "")
        if val:
            try:
                return urllib.parse.urlparse(val).hostname or ""
            except Exception:
                return ""
    return ""


def safe_media_path(video_id: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", video_id or ""):
        return None
    for ext in (".webm", ".mp4", ".mkv", ".mov", ".m3u8"):
        candidate = os.path.join(MEDIA_DIR, video_id + ext)
        if os.path.isfile(candidate):
            return candidate
    return None


PLAYER_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0d7a5f"><link rel="manifest" href="/manifest.webmanifest">
<title>Protected player</title>
<style>
  .overlay{position:fixed;inset:0;background:rgba(20,24,33,.72);display:flex;align-items:center;justify-content:center;z-index:50}
  .modal{background:#fff;color:#16233a;border-radius:14px;width:min(680px,94vw);max-height:94vh;overflow:auto;font-family:sans-serif;box-shadow:0 18px 50px rgba(0,0,0,.45)}
  .mhead{display:flex;justify-content:space-between;align-items:center;padding:16px 20px;border-bottom:1px solid #e5e9f0}
  .mhead h2{margin:0;font-size:19px}
  .mbody{padding:16px 20px}
  .mfoot{display:flex;justify-content:space-between;gap:10px;padding:14px 20px;border-top:1px solid #e5e9f0}
  .btn{border:0;border-radius:8px;padding:10px 18px;font-size:15px;cursor:pointer}
  .btn-primary{background:#0d7a5f;color:#fff}
  .btn-primary:disabled{background:#9db8b0;cursor:default}
  .btn-ghost{background:transparent;color:#33507a}
  .previewWrap{background:#0b1220;border-radius:10px;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center;overflow:hidden}
  .previewWrap video{width:100%;height:100%;object-fit:cover}
  .row{margin:12px 0 4px}
  .row label{display:block;font-size:13px;color:#5b6b82;margin-bottom:4px}
  select{width:100%;padding:9px;border-radius:8px;border:1px solid #c6cfdd;font-size:15px}
  .err{background:#fdecec;border:1px solid #f2b8b8;color:#8a1f1f;border-radius:8px;padding:10px 12px;margin-top:12px}
  .xbtn{background:none;border:0;font-size:20px;cursor:pointer;color:#33507a}
  .player-wrap{position:relative;display:inline-block;max-width:90vw;line-height:0;background:#000}
  .player-wrap video{display:block;max-width:90vw}
  .wm{position:absolute;pointer-events:none;z-index:4;color:rgba(255,255,255,.28);font:700 14px/1.2 sans-serif;text-shadow:0 1px 2px rgba(0,0,0,.8);padding:6px 8px;white-space:nowrap;user-select:none}
  .wm.small{font-size:11px;color:rgba(255,255,255,.2)}
</style></head>
<body style="background:#111;color:#eee;font-family:sans-serif">
<h1>Protected video: __VID__</h1>
<div id="guardMsg" style="display:none;background:#7a1f1f;color:#fff;padding:12px;border-radius:8px;max-width:90vw"><span id="guardText"></span> <button id="resumeBtn" type="button" style="margin-left:10px;padding:6px 14px;border:0;border-radius:6px;cursor:pointer">Resume</button></div>
<div class="player-wrap" id="playerWrap">
  <video id="player" controls preload="metadata" style="max-width:90vw" src="/media/__VID__?token=__TOK__"></video>
  <div id="wmA" class="wm">session</div>
  <div id="wmB" class="wm small">session</div>
</div>
<p>
<button id="fsBtn" type="button">Fullscreen</button>
<span id="guardState">Press play: webcam setup opens first (like joining a call). Frames are processed locally; nothing is uploaded.</span>
</p>
<div id="camCorner" style="position:fixed;right:12px;bottom:12px;width:170px;z-index:5"></div>
<div id="installGate" class="overlay" style="display:none">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="gateTitle">
    <div class="mhead"><h2 id="gateTitle">Install the Watch Session app to watch</h2></div>
    <div class="mbody">
      <video id="helpVideo" autoplay muted loop playsinline controls style="width:100%;border-radius:10px;background:#000" src="/help-video"></video>
      <p>Watch the short video, then install the app on your home screen. Playback unlocks when the app opens from your home screen.</p>
      <button id="installBtn" class="btn btn-primary" style="display:none;width:100%" type="button">Install app</button>
      <div id="iosSteps" style="display:none;margin-top:10px">On iPhone or iPad: tap <b>Share</b>, then <b>Add to Home Screen</b>, then open the app from your home screen.</div>
      <p style="color:#5b6b82;font-size:13px">Struggling? Ask someone to sit with you through these steps. In production the browser path is a watermarked preview, not a hard lockout.</p>
      <button id="gateDemoBtn" class="btn btn-ghost" type="button">Continue in browser (demo)</button>
    </div>
  </div>
</div>
<div id="setupModal" class="overlay" style="display:none">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="setupTitle">
    <div class="mhead"><h2 id="setupTitle">Webcam settings</h2>
      <button id="setupClose" class="xbtn" type="button" aria-label="Close">&#215;</button></div>
    <div class="mbody">
      <div class="previewWrap"><video id="cam" autoplay muted playsinline></video>
        <span id="findingLabel" style="color:#cfe0ff">Finding webcams...</span></div>
      <div id="setupError" class="err" style="display:none"></div>
      <div class="row"><label for="camSelect">Camera</label><select id="camSelect" disabled></select></div>
      <div class="row"><label for="profileSelect">Profile</label>
        <select id="profileSelect">
          <option value="low">Low (640x360)</option>
          <option value="medium" selected>Medium (1280x720)</option>
          <option value="high">High (1920x1080)</option>
        </select></div>
      <div class="row"><label for="brightRange">Brightness</label>
        <input id="brightRange" type="range" min="60" max="160" value="100" style="width:100%"></div>
      <p style="color:#5b6b82;font-size:13px">Your camera feeds the on-device guard only. No video is recorded or uploaded.
      The guard pauses playback if a phone appears or your face leaves the frame.</p>
    </div>
    <div class="mfoot">
      <button id="skipGuardBtn" class="btn btn-ghost" type="button">Continue without camera</button>
      <span>
        <button id="cancelSetupBtn" class="btn btn-ghost" type="button">Cancel</button>
        <button id="startGuardBtn" class="btn btn-primary" type="button" disabled>Start guard and play</button>
      </span>
    </div>
  </div>
</div>
<script>
var player = document.getElementById('player');
var cam = document.getElementById('cam');
var msg = document.getElementById('guardMsg');
var state = document.getElementById('guardState');
var token = new URLSearchParams(location.search).get('token') || '__TOK__';
function decodePayload(t) {
  try {
    var p = t.split('.')[1].replace(/-/g,'+').replace(/_/g,'/');
    while (p.length % 4) p += '=';
    return JSON.parse(atob(p));
  } catch (e) { return {}; }
}
var claims = decodePayload(token);
var wmText = ((claims.nb_user ? claims.nb_user + ' · ' : '') + (claims.jti || 'session')).slice(0, 64);
var wmA = document.getElementById('wmA');
var wmB = document.getElementById('wmB');
wmA.textContent = wmText; wmB.textContent = wmText;
function moveWm() {
  var wrap = document.getElementById('playerWrap');
  if (!wrap || !wmA || !wmB) return;
  var w = wrap.clientWidth || 320; var h = wrap.clientHeight || 180;
  var t = Date.now() / 1000;
  wmA.style.left = (10 + (Math.sin(t * 0.23) * 0.5 + 0.5) * Math.max(10, w - 220)) + 'px';
  wmA.style.top = (10 + (Math.cos(t * 0.19) * 0.5 + 0.5) * Math.max(10, h - 60)) + 'px';
  wmB.style.left = (10 + (Math.sin(t * 0.17 + 1.7) * 0.5 + 0.5) * Math.max(10, w - 200)) + 'px';
  wmB.style.top = (10 + (Math.cos(t * 0.21 + 0.9) * 0.5 + 0.5) * Math.max(10, h - 60)) + 'px';
}
setInterval(moveWm, 900);
moveWm();
function setWmStrong(on) {
  var c = on ? 'rgba(255,255,255,.72)' : 'rgba(255,255,255,.28)';
  var c2 = on ? 'rgba(255,255,255,.45)' : 'rgba(255,255,255,.2)';
  if (wmA) wmA.style.color = c;
  if (wmB) wmB.style.color = c2;
}
var modal = document.getElementById('setupModal');
var errBox = document.getElementById('setupError');
var camSelect = document.getElementById('camSelect');
var profileSelect = document.getElementById('profileSelect');
var startBtn = document.getElementById('startGuardBtn');
var findingLabel = document.getElementById('findingLabel');
var guardOn = false, guardPassed = false, badStreak = 0, goodStreak = 0, wasPlaying = false;
var audioCtx = null, analyser = null, faceLandmarker = null, cooldownUntil = 0;
var SESSION_ID = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now());
function sendEvent(type, detail) {
  try {
    fetch('/api/events', {
      method: 'POST', keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: '__TOK__', video_id: '__VID__', session_id: SESSION_ID, type: type, detail: detail || '' })
    }).catch(function(){});
  } catch (e) {}
}
var mouthHistory = [], loudStreakMs = 0, lastAudioT = 0;
var stream = null, requestSeq = 0;
var PROFILES = {
  low: { width: { ideal: 640 }, height: { ideal: 360 }, frameRate: { ideal: 15 } },
  medium: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
  high: { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } }
};
function showGuard(text, kind) {
  document.getElementById('guardText').textContent = text;
  msg.style.display = 'block';
  sendEvent('violation_' + (kind || 'unknown'), text);
  player.style.filter = 'blur(24px) grayscale(1)';
  setWmStrong(true);
  if (!player.paused) { wasPlaying = true; player.pause(); }
}
function clearGuard() {
  msg.style.display = 'none';
  player.style.filter = '';
  setWmStrong(false);
  if (wasPlaying) { player.play().catch(function(){}); wasPlaying = false; }
}
document.getElementById('resumeBtn').onclick = function() {
  cooldownUntil = Date.now() + 15000;
  sendEvent('guard_resumed_by_user', '');
  badStreak = 0; loudStreakMs = 0; mouthHistory = [];
  clearGuard();
  state.textContent = 'Resumed by viewer (guard cooldown 15s).';
};
document.addEventListener('visibilitychange', function() {
  if (document.hidden && !player.paused) { player.style.filter = 'blur(24px) grayscale(1)'; setWmStrong(true); player.pause(); }
});
window.addEventListener('blur', function() {
  if (!player.paused) { player.style.filter = 'blur(24px) grayscale(1)'; setWmStrong(true); player.pause(); }
});
document.getElementById('fsBtn').onclick = function() {
  var el = document.getElementById('playerWrap') || player;
  if (el.requestFullscreen) el.requestFullscreen().catch(function(){});
};
document.getElementById('brightRange').oninput = function() {
  cam.style.filter = 'brightness(' + this.value + '%)';
};
function stopStream() {
  if (stream) { stream.getTracks().forEach(function(t) { t.stop(); }); stream = null; }
  cam.srcObject = null;
}
function gumErrorMessage(name) {
  if (name === 'NotAllowedError') return 'Camera permission denied. Allow camera access in your browser site settings, then reopen setup.';
  if (name === 'NotReadableError') return 'Camera is busy or blocked by another application. Close apps using the camera (for example a recorder or meeting app), then try again.';
  if (name === 'NotFoundError') return 'No webcam found on this device.';
  if (name === 'OverconstrainedError') return 'Selected camera/profile combination is not supported. Try Medium profile or another camera.';
  return 'Could not start the camera.';
}
async function getCameraStream(deviceId, profileName) {
  var mySeq = ++requestSeq;
  var constraints = { audio: false, video: Object.assign({}, PROFILES[profileName] || PROFILES.medium) };
  if (deviceId) constraints.video.deviceId = { exact: deviceId };
  var newStream;
  try {
    newStream = await navigator.mediaDevices.getUserMedia(constraints);
  } catch (e) {
    if (e.name === 'OverconstrainedError') {
      newStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    } else { throw e; }
  }
  if (mySeq !== requestSeq) { newStream.getTracks().forEach(function(t) { t.stop(); }); return null; }
  stopStream();
  stream = newStream;
  cam.srcObject = stream;
  await cam.play().catch(function(){});
  return stream;
}
async function initSetup() {
  sendEvent('presession_opened', '');
  modal.style.display = 'flex';
  errBox.style.display = 'none';
  startBtn.disabled = true;
  findingLabel.style.display = 'block';
  camSelect.innerHTML = ''; camSelect.disabled = true;
  var savedDevice = localStorage.getItem('guardDeviceId') || '';
  var savedProfile = localStorage.getItem('guardProfile') || 'medium';
  profileSelect.value = PROFILES[savedProfile] ? savedProfile : 'medium';
  try {
    var perm = null;
    try { perm = await navigator.permissions.query({ name: 'camera' }); } catch (e) {}
    if (perm && perm.state === 'denied') throw { name: 'NotAllowedError' };
    var devices = (await navigator.mediaDevices.enumerateDevices()).filter(function(d) { return d.kind === 'videoinput'; });
    if (!devices.length) throw { name: 'NotFoundError' };
    devices.forEach(function(d, i) {
      var opt = document.createElement('option');
      opt.value = d.deviceId;
      opt.textContent = d.label || ('Camera ' + (i + 1));
      camSelect.appendChild(opt);
    });
    var chosen = devices.some(function(d) { return d.deviceId === savedDevice; }) ? savedDevice : devices[0].deviceId;
    camSelect.value = chosen; camSelect.disabled = false;
    await getCameraStream(chosen, profileSelect.value);
    findingLabel.style.display = 'none';
    startBtn.disabled = false;
    state.textContent = 'Camera preview ready. Start guard to play.';
  } catch (e) {
    findingLabel.style.display = 'none';
    cam.style.display = 'none';
    errBox.textContent = gumErrorMessage(e.name || 'Error');
    errBox.style.display = 'block';
    state.textContent = 'Camera setup problem: ' + errBox.textContent;
  }
}
function closeSetup() {
  modal.style.display = 'none';
}
function cancelSetup() {
  sendEvent('presession_cancelled', '');
  closeSetup(); stopStream(); cam.style.display = '';
  state.textContent = 'Guard not completed. Press play to set up the camera.';
}
camSelect.onchange = async function() {
  try { await getCameraStream(camSelect.value, profileSelect.value); }
  catch (e) { errBox.textContent = gumErrorMessage(e.name || 'Error'); errBox.style.display = 'block'; startBtn.disabled = true; }
};
profileSelect.onchange = async function() {
  try { await getCameraStream(camSelect.value, profileSelect.value); }
  catch (e) { errBox.textContent = gumErrorMessage(e.name || 'Error'); errBox.style.display = 'block'; startBtn.disabled = true; }
};
document.getElementById('setupClose').onclick = cancelSetup;
document.getElementById('cancelSetupBtn').onclick = cancelSetup;
document.getElementById('skipGuardBtn').onclick = function() {
  guardPassed = true; sendEvent('guard_skipped', ''); closeSetup(); stopStream(); cam.style.display = '';
  state.textContent = 'Guard skipped for this session. Playback unlocked.';
  player.play().catch(function(){});
};
function loadScript(src) {
  return new Promise(function(resolve, reject) {
    var s = document.createElement('script'); s.src = src;
    s.onload = resolve; s.onerror = reject; document.head.appendChild(s);
  });
}
async function guardLoop(model) {
  while (guardOn) {
    var preds = [];
    try { preds = await model.detect(cam); } catch (e) { preds = []; }
    var phone = preds.some(function(p) { return p.class === 'cell phone' && p.score >= 0.55; });
    var people = preds.filter(function(p) { return p.class === 'person'; }).length;
    var bad = null, badKind = 'face';
    if (phone) { bad = 'Put the phone down.'; badKind = 'phone'; }
    else if (people !== 1) bad = 'Show your face to the camera.';
    if (bad) {
      badStreak++; goodStreak = 0;
      if (badStreak >= 3) showGuard(bad + ' Playback paused.', badKind);
    } else {
      goodStreak++; badStreak = 0;
      if (goodStreak >= 2 && msg.style.display !== 'none') clearGuard();
    }
    await new Promise(function(r) { setTimeout(r, 600); });
  }
}
function mouthAspect(lms) {
  var d = function(a, b) { return Math.hypot(lms[a].x - lms[b].x, lms[a].y - lms[b].y); };
  var w = d(61, 291);
  return w > 0 ? d(13, 14) / w : 0;
}
async function audioFaceLoop() {
  var buf = new Float32Array(1024);
  while (guardOn) {
    var now = Date.now();
    var dt = lastAudioT ? now - lastAudioT : 250;
    lastAudioT = now;
    var rms = 0;
    if (analyser) {
      analyser.getFloatTimeDomainData(buf);
      var sum = 0;
      for (var i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      rms = Math.sqrt(sum / buf.length);
    }
    var loud = rms > 0.08;
    loudStreakMs = loud ? loudStreakMs + dt : 0;
    var mouthMoving = false, facePresent = false;
    if (faceLandmarker) {
      try {
        var res = faceLandmarker.detectForVideo(cam, now);
        if (res.faceLandmarks && res.faceLandmarks.length) {
          facePresent = true;
          mouthHistory.push(mouthAspect(res.faceLandmarks[0]));
          if (mouthHistory.length > 12) mouthHistory.shift();
          if (mouthHistory.length >= 8) {
            var mean = mouthHistory.reduce(function(a, b) { return a + b; }, 0) / mouthHistory.length;
            var variance = mouthHistory.reduce(function(a, b) { return a + (b - mean) * (b - mean); }, 0) / mouthHistory.length;
            mouthMoving = Math.sqrt(variance) > 0.035;
          }
        } else { mouthHistory = []; }
      } catch (e) {}
    }
    if (now > cooldownUntil && loud && mouthMoving && loudStreakMs >= 1200) {
      showGuard('Talking detected near you. If this is wrong (TV, family, street noise), tap Resume.', 'talking');
      loudStreakMs = 0;
    }
    await new Promise(function(r) { setTimeout(r, 250); });
  }
}
document.getElementById('startGuardBtn').onclick = async function() {
  if (!stream) return;
  try {
    localStorage.setItem('guardDeviceId', camSelect.value);
    localStorage.setItem('guardProfile', profileSelect.value);
    state.textContent = 'Loading guard model (one time)...';
    await loadScript('https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.20.0/dist/tf.min.js');
    await loadScript('https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js');
    var model = await cocoSsd.load();
    guardOn = true; guardPassed = true;
    closeSetup();
    document.getElementById('camCorner').appendChild(cam);
    cam.style.width = '100%'; cam.style.display = 'block';
    state.textContent = 'Guard ON: phone or missing/extra face pauses playback. Processing is local only.';
    guardLoop(model);
    try {
      var micStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 1024;
      audioCtx.createMediaStreamSource(micStream).connect(analyser);
      var visionUrl = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14';
      var vision = await import(visionUrl + '/vision_bundle.mjs');
      var fileset = await vision.FilesetResolver.forVisionTasks(visionUrl + '/wasm');
      faceLandmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
        baseOptions: {
          modelAssetPath: 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
          delegate: 'GPU'
        },
        runningMode: 'VIDEO',
        numFaces: 2
      });
      audioFaceLoop();
      state.textContent = 'Guard ON: phone, face, mic-level + lip-movement. Local only; Resume tap overrides for 15s.';
    sendEvent('watch_session_started', 'guard on');
    } catch (e) {
      state.textContent = 'Guard ON (phone/face only). Mic or face-landmark guard unavailable: ' + e.message;
    }
    player.play().catch(function(){});
  } catch (e) {
    state.textContent = 'Guard model failed: ' + e.message + ' (network needed for model CDN)';
  }
};
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(function(){});
}
var gatePassed = new URLSearchParams(location.search).get('gate') === '0';
function isStandalone() {
  return (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
}
if (isStandalone()) gatePassed = true;
var deferredInstall = null;
function installPassed() {
  gatePassed = true;
  document.getElementById('installGate').style.display = 'none';
  sendEvent('pwa_installed', '');
  state.textContent = 'App installed. You can continue.';
}
window.addEventListener('beforeinstallprompt', function(e) {
  e.preventDefault();
  deferredInstall = e;
  document.getElementById('installBtn').style.display = '';
});
window.addEventListener('appinstalled', installPassed);
setInterval(function() { if (!gatePassed && isStandalone()) installPassed(); }, 1500);
document.getElementById('installBtn').onclick = async function() {
  if (!deferredInstall) return;
  deferredInstall.prompt();
  var choice = await deferredInstall.userChoice;
  if (choice.outcome === 'accepted') sendEvent('pwa_install_accepted', '');
  deferredInstall = null;
};
document.getElementById('gateDemoBtn').onclick = function() {
  gatePassed = true;
  document.getElementById('installGate').style.display = 'none';
  sendEvent('pwa_gate_bypassed_demo', '');
  state.textContent = 'Continuing in browser (demo bypass). Production: watermarked preview.';
};
if (/iPhone|iPad|iPod/.test(navigator.userAgent) && !isStandalone()) {
  document.getElementById('iosSteps').style.display = '';
}
player.addEventListener('play', function() {
  if (!gatePassed) {
    player.pause();
    document.getElementById('installGate').style.display = 'flex';
    var hv = document.getElementById('helpVideo');
    if (hv) hv.play().catch(function(){});
    sendEvent('pwa_gate_shown', '');
  } else if (!guardPassed && !guardOn) {
    player.pause();
    initSetup();
  } else {
    player.style.filter = '';
    setWmStrong(false);
  }
});
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        parts = [p for p in parsed.path.split("/") if p]
        if parsed.path == "/health":
            return self.send_json(200, {"ok": True, "managed_mode": MANAGED_MODE})
        static_files = {
            "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
            "/sw.js": ("sw.js", "application/javascript"),
            "/icon-192.png": ("icon-192.png", "image/png"),
            "/icon-512.png": ("icon-512.png", "image/png"),
        }
        if parsed.path in static_files:
            fname, ctype = static_files[parsed.path]
            fpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), fname)
            if not os.path.isfile(fpath):
                return self.send_json(404, {"error": "not found"})
            data = open(fpath, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if parsed.path == "/help-video":
            help_path = os.path.join(MEDIA_DIR, "HQ1A2qVLTn4.webm")
            if not os.path.isfile(help_path):
                return self.send_json(404, {"error": "no help video"})
            return self.serve_file(help_path)
        if len(parts) == 2 and parts[0] in ("play", "media"):
            video_id = urllib.parse.unquote(parts[1])
            token = qs.get("token", [""])[0]
            origin = request_origin_host(self.headers)
            ok, reason = verify_token(token, video_id, origin)
            if not ok:
                return self.send_json(403, {"error": reason})
            if parts[0] == "play":
                body = PLAYER_PAGE.replace("__VID__", urllib.parse.quote(video_id)).replace("__TOK__", token).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            path = safe_media_path(video_id)
            if not path:
                return self.send_json(404, {"error": "not found"})
            return self.serve_file(path)
        return self.send_json(404, {"error": "not found"})

    def serve_file(self, path):
        size = os.path.getsize(path)
        range_header = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d+)-(\d*)$", range_header or "")
        start, end = (0, size - 1) if not m else (
            int(m.group(1)), int(m.group(2)) if m.group(2) else size - 1)
        if start > end or end >= size and m:
            end = size - 1
        length = end - start + 1
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Accept-Ranges", "bytes")
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def handle_event(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self.send_json(400, {"error": "bad json"})
        video_id = str(data.get("video_id", ""))
        token = str(data.get("token", ""))
        origin = request_origin_host(self.headers)
        ok, reason = verify_token(token, video_id, origin)
        if not ok:
            return self.send_json(403, {"error": reason})
        try:
            claims = json.loads(b64url_decode(token.split(".")[1]))
            jti = claims.get("jti", "")
            nb_user = claims.get("nb_user", "")
        except Exception:
            jti, nb_user = "", ""
        record = {
            "ts": int(time.time()),
            "session_id": str(data.get("session_id", "")),
            "token_jti": jti,
            "nb_user": nb_user,
            "video_id": video_id,
            "type": str(data.get("type", ""))[:60],
            "detail": str(data.get("detail", ""))[:200],
        }
        if not record["type"]:
            return self.send_json(400, {"error": "missing type"})
        with open(SESSION_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return self.send_json(202, {"logged": True})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/events":
            return self.handle_event()
        if parsed.path != "/api/token":
            return self.send_json(404, {"error": "not found"})
        if not hmac.compare_digest(self.headers.get("X-API-Key", ""), API_KEY):
            return self.send_json(401, {"error": "bad api key"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self.send_json(400, {"error": "bad json"})
        video_id = str(data.get("video_id", ""))
        if not video_id or not safe_media_path(video_id):
            return self.send_json(404, {"error": "unknown video"})
        # Managed mode (NetBird/VPN): reverse proxy injects X-Netbird-User
        # after OIDC enrolment; direct clients cannot reach this origin
        # because the token service itself sits behind the VPN boundary.
        nb_user = self.headers.get("X-Netbird-User", "")
        if MANAGED_MODE and not nb_user:
            return self.send_json(403, {"error": "managed identity required"})
        ttl = int(data.get("ttl_seconds", 600))
        origin = str(data.get("origin_host", ""))
        token = make_token(video_id, ttl, origin, nb_user=nb_user)
        return self.send_json(200, {"token": token, "expires_in": ttl,
                                     "video_id": video_id})


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"token server on http://127.0.0.1:{PORT}  media_dir={MEDIA_DIR}")
    server.serve_forever()


if __name__ == "__main__":
    main()
