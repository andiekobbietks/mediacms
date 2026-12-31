"""Managed-mode (NetBird identity) mint checks. Run: python test_managed.py"""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import token_server as ts

VIDEO = "HQ1A2qVLTn4"
BASE = None


def call(method, path, headers=None, body=None):
    req = urllib.request.Request(
        BASE + path, method=method, headers=headers or {},
        data=json.dumps(body).encode() if body is not None else None)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not ok:
        raise SystemExit(1)


def main():
    global BASE
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ts.Handler)
    BASE = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        ts.MANAGED_MODE = True
        code, _ = call("POST", "/api/token", {"X-API-Key": ts.API_KEY},
                       {"video_id": VIDEO, "ttl_seconds": 600})
        check("managed: mint without NetBird identity rejected (403)", code == 403, f"got {code}")

        headers = {"X-API-Key": ts.API_KEY, "X-Netbird-User": "alice@example"}
        code, body = call("POST", "/api/token", headers,
                          {"video_id": VIDEO, "ttl_seconds": 600})
        check("managed: mint with NetBird identity (200)", code == 200, f"got {code}")
        token = json.loads(body)["token"]
        claims = json.loads(ts.b64url_decode(token.split(".")[1]))
        check("token bound to NetBird user", claims.get("nb_user") == "alice@example", str(claims)[:160])

        code, _ = call("GET", f"/media/{VIDEO}?token={token}", {"Origin": "https://mysite.example"})
        check("managed token plays media (200)", code == 200, f"got {code}")

        ts.MANAGED_MODE = False
        code, _ = call("POST", "/api/token", {"X-API-Key": ts.API_KEY},
                       {"video_id": VIDEO, "ttl_seconds": 600})
        check("unmanaged: mint without identity still works (200)", code == 200, f"got {code}")
        print("\nALL PASS")
    finally:
        srv.shutdown()
        ts.MANAGED_MODE = False


if __name__ == "__main__":
    main()
