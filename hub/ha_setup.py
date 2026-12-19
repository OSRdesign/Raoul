"""Give Raoul's brain your Home Assistant. Run on the machine he lives on:  .venv/bin/python ha_setup.py

First, in Home Assistant: add the "Model Context Protocol Server" integration, expose only the things Raoul may
control, and create a long-lived access token (your profile, Security tab). The token is typed here, checked,
and kept in ha.json (readable by you only).
"""
import getpass
import json
import os
import pathlib
import urllib.error
import urllib.request

FILE = pathlib.Path(__file__).parent / "ha.json"


def check(url, token):
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "raoul", "version": "0.1"}}}
    req = urllib.request.Request(url + "/api/mcp", json.dumps(body).encode(), {
        "Authorization": "Bearer " + token, "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=10) as r:
        r.read(100)


def main():
    url = input("Home Assistant address (for example http://192.168.1.10:8123): ").strip().rstrip("/")
    token = getpass.getpass("Long-lived access token (nothing shows while you paste): ").strip()
    try:
        check(url, token)
    except urllib.error.HTTPError as e:
        hint = {401: "the token was refused", 404: "the MCP Server integration is not added"}.get(e.code, "")
        return print(f"Home Assistant answered {e.code} {hint}. Nothing saved.")
    except (OSError, ValueError) as e:
        return print(f"Could not reach it: {e}. Nothing saved.")
    FILE.write_text(json.dumps({"url": url, "token": token}))
    os.chmod(FILE, 0o600)
    print("Connected. Restart the brain:  systemctl --user restart raoul-brain")


if __name__ == "__main__":
    main()
