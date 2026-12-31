import json, urllib.request, threading
from http.server import ThreadingHTTPServer
import token_server as ts

srv = ThreadingHTTPServer(("127.0.0.1", 0), ts.Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"
tok = ts.make_token(ts.__dict__.get("VIDEO", "HQ1A2qVLTn4"), 600, "mysite.example")
req = urllib.request.Request(f"{base}/play/HQ1A2qVLTn4?token={tok}", headers={"Origin": "https://mysite.example"})
body = urllib.request.urlopen(req, timeout=15).read().decode()
for needle in ("setupModal", "startGuardBtn", "Continue without camera", "installGate", "beforeinstallprompt", "manifest.webmanifest", "Put the phone down.", "Show your face to the camera.", "playerWrap", "wmA", "setWmStrong", "blur(24px) grayscale(1)", "__VID__", "__TOK__", "HQ1A2qVLTn4"):
    print(needle, "->", body.count(needle))
srv.shutdown()
