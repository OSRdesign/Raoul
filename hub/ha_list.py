"""List what Home Assistant exposes to Raoul; extra words filter the list:  ha_list.py power energy"""
import json
import pathlib
import sys
import urllib.request

c = json.loads((pathlib.Path(__file__).parent / "ha.json").read_text())
sid = None


def rpc(method, params, i):
    global sid
    headers = {"Authorization": "Bearer " + c["token"], "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    if sid:
        headers["Mcp-Session-Id"] = sid
    body = json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}).encode()
    with urllib.request.urlopen(urllib.request.Request(c["url"] + "/api/mcp", body, headers), timeout=10) as r:
        sid = r.headers.get("Mcp-Session-Id") or sid
        text = r.read().decode()
    if text.startswith(("event", "data")):
        text = [line[5:] for line in text.splitlines() if line.startswith("data:")][0]
    return json.loads(text)


rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "raoul", "version": "0.1"}}, 1)
out = rpc("tools/call", {"name": "homeassistant__GetLiveContext", "arguments": {}}, 2)["result"]["content"][0]["text"]
try:
    out = json.loads(out)["result"]
except (ValueError, KeyError):
    pass
blocks = [b.strip() for b in out.split("- names: ")[1:]]
print("exposed entities:", len(blocks))
words = [w.lower() for w in sys.argv[1:]]
for b in blocks:
    if not words or any(w in b.lower() for w in words):
        print("- " + b.replace("\n", " | ")[:180])
