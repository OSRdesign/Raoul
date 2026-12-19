"""Claude Code hook: tell the Raoul hub what this session is doing; answer permissions from its button.

Always exits 0 and stays silent unless the button decided, so it can never block or change a session on its own.
If the hub is not running it does nothing.
"""
import json
import os
import pathlib
import sys
import socket
import urllib.request

HERE = pathlib.Path(__file__).parent
# run from a checkout the hub is beside us; run from the plugin it is the one /raoul:setup put in ~/.raoul
HOME = pathlib.Path(os.environ.get("RAOUL_HOME") or pathlib.Path.home() / ".raoul")
STATE = HERE if (HERE / "token").exists() else HOME / "hub"


def main():
    try:
        event = json.loads(sys.stdin.buffer.read())
        socket.create_connection(("127.0.0.1", 8765), timeout=0.15).close()  # hub off: leave at once
        ask = event.get("hook_event_name") == "PermissionRequest"
        req = urllib.request.Request(
            "http://127.0.0.1:8765" + ("/permission" if ask else "/event"), json.dumps(event).encode(),
            {"X-Raoul-Token": (STATE / "token").read_text(), "Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=25 if ask else 1.5) as r:
            decision = json.load(r).get("decision") if ask else None
        if decision in ("allow", "deny"):
            answer = {"behavior": decision}
            if decision == "deny":
                answer["message"] = "Denied on Raoul."
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": answer}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
