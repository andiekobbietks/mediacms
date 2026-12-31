"""Self-test for the watch-session events endpoint. Run after token tests."""
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import token_server as ts

VIDEO = "HQ1A2qVLTn4"
LOG = ts.SESSION_LOG
BASE = None


def start_server():
    global BASE
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ts.Handler)
    BASE = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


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
    before = 0
    if os.path.isfile(LOG):
        with open(LOG, encoding="utf-8") as fh:
            before = len(fh.readlines())
    srv = start_server()
    try:
        code, body = call("POST", "/api/token", {"X-API-Key": ts.API_KEY},
                          {"video_id": VIDEO, "ttl_seconds": 600})
        check("mint token (200)", code == 200, f"got {code}")
        token = json.loads(body)["token"]

        event = {"token": token, "video_id": VIDEO, "session_id": "test-session-1",
                 "type": "watch_session_started", "detail": "guard on"}
        code, _ = call("POST", "/api/events", body=event)
        check("valid event accepted (202)", code == 202, f"got {code}")

        bad = dict(event, token=token[:-3] + "AAA")
        code, _ = call("POST", "/api/events", body=bad)
        check("tampered-token event rejected (403)", code == 403, f"got {code}")

        code, _ = call("POST", "/api/events",
                       body=dict(event, type=""))
        check("empty-type event rejected (400)", code == 400, f"got {code}")

        with open(LOG, encoding="utf-8") as fh:
            lines = fh.readlines()
        check("exactly one new log line", len(lines) == before + 1,
              f"{before} -> {len(lines)}")
        rec = json.loads(lines[-1])
        check("log line fields",
              rec["type"] == "watch_session_started"
              and rec["session_id"] == "test-session-1"
              and rec["video_id"] == VIDEO and bool(rec["token_jti"]),
              str(rec)[:160])
        print("\nALL PASS")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
