"""Session routing, plus the channel push from mcp_server.py, with no board needed."""
import json, os, pathlib, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HUB = pathlib.Path(__file__).resolve().parent.parent / "hub"
sys.path.insert(0, str(HUB))
from hub import Hub

h = Hub.__new__(Hub)
h.sessions, h.active, h.state_lock, h.owed = {}, None, threading.Lock(), {}
h.started, h.lost = 0, set()
assert h.route("hello") == "nobody"
h.register("a", "weather station")
assert h.route("hello") == "deaf"
h.register("a", "weather station", wait=20)
h.register("b", "notes")  # a newer session that cannot hear must not steal the voice
assert h.route("what time is it") == "weather station"
h.register("b", "notes", wait=20)
assert h.route("hello") == "notes"
assert h.route("switch to weather station.") == "switched" and h.active == "a"
assert h.route("notes, read the last one") == "notes"
print("routing ok")

queued = ["what is on my desk?"]


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))  # hooks may call too: only /poll gets the text
        body = json.dumps({"text": queued.pop() if queued and self.path == "/poll" else None}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)  # a free port: a running hub keeps 8765
threading.Thread(target=srv.serve_forever, daemon=True).start()
p = subprocess.Popen([sys.executable, str(HUB / "mcp_server.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                     env={**os.environ, "RAOUL_CHANNEL": "1", "RAOUL_PORT": str(srv.server_port)})
for m in ({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
          {"jsonrpc": "2.0", "method": "notifications/initialized"}):
    p.stdin.write(json.dumps(m) + "\n")
    p.stdin.flush()
assert "claude/channel" in json.loads(p.stdout.readline())["result"]["capabilities"]["experimental"]
push = json.loads(p.stdout.readline())
assert push["method"] == "notifications/claude/channel" and push["params"]["content"] == "what is on my desk?"
print("channel push ok:", push["params"])
p.kill()
