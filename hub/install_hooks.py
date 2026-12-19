"""Connect Claude Code to Raoul (user settings): activity on the screen, spoken answers, button approvals.

    install_hooks.py            add (a copy of settings.json is kept beside it)
    install_hooks.py --remove   take only Raoul's entries out again
"""
import json
import os
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).parent
CONFIG = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
SETTINGS = CONFIG / "settings.json"
EXE = str(HERE / ".venv" / "Scripts" / "python.exe")
HOOK = str(HERE / "hook.py")
EVENTS = ["UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Notification", "Stop",
          "SessionEnd", "PermissionRequest"]
ALLOW = ["mcp__raoul__say", "mcp__raoul__show", "mcp__raoul__listen", "mcp__raoul__ask"]  # the camera still asks


def mine(entry):
    return any(HOOK in map(str, h.get("args", [])) for h in entry.get("hooks", []))


def main():
    settings = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    backup = SETTINGS.with_name("settings.json.before-raoul")
    if SETTINGS.exists() and not backup.exists():
        shutil.copy(SETTINGS, backup)
    remove = "--remove" in sys.argv
    hooks = settings.setdefault("hooks", {})
    for event in EVENTS:
        entries = [e for e in hooks.get(event, []) if not mine(e)]
        if not remove:
            h = {"type": "command", "command": EXE, "args": [HOOK],
                 "timeout": 30 if event == "PermissionRequest" else 5}
            if event not in ("PermissionRequest", "Stop", "SessionEnd", "UserPromptSubmit"):
                h["async"] = True
            entries.append({"hooks": [h]})
        if entries:
            hooks[event] = entries
        else:
            hooks.pop(event, None)
    allow = settings.setdefault("permissions", {}).setdefault("allow", [])
    for rule in ALLOW:
        if remove and rule in allow:
            allow.remove(rule)
        elif not remove and rule not in allow:
            allow.append(rule)
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("removed" if remove else f"installed for {len(EVENTS)} events; previous settings in {backup.name}")


if __name__ == "__main__":
    main()
