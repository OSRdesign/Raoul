"""Claude Code hook: tell the Raoul hub what this session is doing; answer permissions from its button.

Always exits 0 and stays silent unless the button decided, so it can never block or change a session on its own.
If the hub is not running it does nothing.
"""
import json
import os
import pathlib
import sys
import socket

HERE = pathlib.Path(__file__).parent
# run from a checkout the hub is beside us; run from the plugin it is the one /raoul:setup put in ~/.raoul
HOME = pathlib.Path(os.environ.get("RAOUL_HOME") or pathlib.Path.home() / ".raoul")
STATE = HERE if (HERE / "token").exists() else HOME / "hub"


def main():
    try:
        event = json.loads(sys.stdin.buffer.read())
        sock = socket.create_connection(("127.0.0.1", 8765), timeout=0.05)  # hub off: leave at once
        import http.client  # only once someone is there: it is most of this script's start-up time
        ask = event.get("hook_event_name") == "PermissionRequest"
        sock.settimeout(25 if ask else 1.5)
        c = http.client.HTTPConnection("127.0.0.1", 8765)  # plain http.client: no proxy gets in the way
        c.sock = sock
        c.request("POST", "/permission" if ask else "/event", json.dumps(event).encode(),
                  {"X-Raoul-Token": (STATE / "token").read_text(), "Content-Type": "application/json",
                   "Connection": "close"})
        r = c.getresponse()
        decision = json.load(r).get("decision") if ask and r.status == 200 else None
        if decision in ("allow", "deny"):
            answer = {"behavior": decision}
            if decision == "deny":
                answer["message"] = "Denied on Raoul."
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": answer}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
