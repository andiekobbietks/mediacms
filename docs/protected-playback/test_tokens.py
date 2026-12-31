"""Self-test for token_server.py. Run: python test_tokens.py"""
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import token_server as ts

VIDEO = "HQ1A2qVLTn4"  # protected demo asset already in MEDIA_DIR
ORIGIN = {"Origin": "https://mysite.example"}
BASE = None


def start_server():
    global BASE
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ts.Handler)
    port = srv.server_address[1]
    BASE = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def call(method, path, headers=None, body=None):
    req = urllib.request.Request(
        BASE + path, method=method,
        headers=headers or {},
        data=json.dumps(body).encode() if body is not None else None,
    )
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, condition, extra=""):
    print(("PASS " if condition else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not condition:
        raise SystemExit(1)


def main():
    if not ts.safe_media_path(VIDEO):
        raise SystemExit(f"demo asset not found in {ts.MEDIA_DIR}")
    srv = start_server()
    try:
        # 1. Minting without API key is rejected.
        code, _ = call("POST", "/api/token", body={"video_id": VIDEO})
        check("mint without API key rejected (401)", code == 401, f"got {code}")

        # 2. Mint with API key works.
        code, body = call("POST", "/api/token",
                          {"X-API-Key": ts.API_KEY},
                          {"video_id": VIDEO, "ttl_seconds": 600,
                           "origin_host": "mysite.example"})
        check("mint with API key (200)", code == 200, f"got {code}")
        token = json.loads(body)["token"]

        # 3. Player page loads with valid token and allowed origin.
        code, body = call("GET", f"/play/{VIDEO}?token={token}", ORIGIN)
        check("play page with valid token (200)", code == 200 and b"<video" in body)

        # 4. Media bytes served with valid token.
        code, body = call("GET", f"/media/{VIDEO}?token={token}", ORIGIN)
        media_path = ts.safe_media_path(VIDEO)
        assert media_path is not None
        expected = os.path.getsize(media_path)
        check("media with valid token (200, full bytes)",
              code == 200 and len(body) == expected, f"{len(body)}/{expected}")

        # 5. No token: rejected.
        code, _ = call("GET", f"/media/{VIDEO}", ORIGIN)
        check("media without token rejected (403)", code == 403, f"got {code}")

        # 6. Tampered token: rejected.
        bad = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
        code, _ = call("GET", f"/media/{VIDEO}?token={bad}", ORIGIN)
        check("tampered token rejected (403)", code == 403, f"got {code}")

        # 7. Expired token: rejected.
        expired = ts.make_token(VIDEO, ttl_seconds=-60, origin_host="mysite.example")
        code, _ = call("GET", f"/media/{VIDEO}?token={expired}", ORIGIN)
        check("expired token rejected (403)", code == 403, f"got {code}")

        # 8. Wrong origin: rejected.
        code, _ = call("GET", f"/media/{VIDEO}?token={token}",
                       {"Origin": "https://evil.example"})
        check("wrong origin rejected (403)", code == 403, f"got {code}")

        # 9. Token for another video: rejected.
        code, _ = call("GET", f"/media/Po6cgW2jAdY?token={token}", ORIGIN)
        check("token for other video rejected (403)", code == 403, f"got {code}")

        print("\nALL PASS")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
