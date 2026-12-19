"""Take out of the user settings what an install made by hand, before the plugin, put there.

    install_hooks.py --remove
"""
import json
import os
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).parent
CONFIG = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
SETTINGS = CONFIG / "settings.json"
HOOK = str(HERE / "hook.py")
ALLOW = ["mcp__raoul__say", "mcp__raoul__show", "mcp__raoul__listen", "mcp__raoul__ask"]


def mine(entry):
    return any(HOOK in map(str, h.get("args", [])) for h in entry.get("hooks", []))


def main():
    if "--remove" not in sys.argv:
        sys.exit("The plugin adds the hooks itself: /raoul:setup\n" + __doc__)
    if not SETTINGS.exists():
        return print("nothing to remove")
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    backup = SETTINGS.with_name("settings.json.before-raoul")
    if not backup.exists():
        shutil.copy(SETTINGS, backup)
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        hooks[event] = [e for e in hooks[event] if not mine(e)]
        if not hooks[event]:
            del hooks[event]
    allow = settings.get("permissions", {}).get("allow", [])
    allow[:] = [r for r in allow if r not in ALLOW]
    SETTINGS.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("removed")


if __name__ == "__main__":
    main()
