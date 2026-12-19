"""Drive mcp_server.py the way Claude Code would, against a running hub."""
import base64, json, pathlib, subprocess, sys, time

p = subprocess.Popen([sys.executable, str(pathlib.Path(__file__).resolve().parent.parent / "hub" / "mcp_server.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def rpc(method, params=None, rid=None):
    m = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        m["id"] = rid
    p.stdin.write(json.dumps(m) + "\n")
    p.stdin.flush()
    return json.loads(p.stdout.readline()) if rid is not None else None


print("init:", rpc("initialize", {"protocolVersion": "2025-06-18"}, 1)["result"]["serverInfo"])
rpc("notifications/initialized")
print("tools:", [t["name"] for t in rpc("tools/list", {}, 2)["result"]["tools"]])
for i, (name, args) in enumerate((("show", {"title": "Testing", "body": "Hello from Claude. Accents: été"}),
                                  ("say", {"text": "Testing, one two three."}), ("see", {}),
                                  ("listen", {"seconds": 3})), 3):
    t0 = time.time()
    res = rpc("tools/call", {"name": name, "arguments": args}, i)["result"]
    out = [c.get("text") or f"<{c['mimeType']} {len(base64.b64decode(c['data']))} bytes>" for c in res["content"]]
    print(f"{name}: {'ERROR ' if res.get('isError') else ''}{out} ({time.time() - t0:.1f}s)")
p.stdin.close()
