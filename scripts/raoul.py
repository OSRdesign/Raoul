"""Everything /raoul:setup does, one step per command. Standard library only until "install" has run.

    check                           what is here: Python, boards on USB, what is already installed (JSON)
    install [--lang en] [--board core2|fnk0104]   the hub into ~/.raoul/hub: files, Python packages, voices, speech model
    flash lafvin|core2|fnk0104 PORT  put the ready-made firmware on a board  (--backup: keep the old one first)
    allow [--remove]                let Raoul's say/show/listen/ask run without a prompt
    server HOST [--board core2|fnk0104 | --core2] [--parakeet] [--lang en]    install the always-on part on HOST over ssh
    remove                          take out the permission rules and, with --files, ~/.raoul
"""
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = pathlib.Path(os.environ.get("RAOUL_HOME") or pathlib.Path.home() / ".raoul")
HUB = HOME / "hub"
PYTHON = HUB / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
CONFIG = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
VOICES = ("en_US-ryan-medium", "fr_FR-upmc-medium", "en_US-hfc_male-medium", "en_GB-cori-medium", "fr_FR-siwis-medium",
          "en_GB-alan-medium", "en_US-joe-medium", "fr_FR-tom-medium", "en_US-lessac-medium")  # the last seven are the other characters'
BOARDS = {"lafvin": ("esp32s3", {(0x303A, 0x1001)}), "core2": ("esp32", {(0x1A86, 0x55D4), (0x10C4, 0xEA60)}),
          "fnk0104": ("esp32s3", {(0x303A, 0x1001)})}  # to the hub, a Core2 on the chip's own USB
RULES = [f"mcp__plugin_raoul_raoul__{t}" for t in ("say", "show", "listen", "ask")]  # the camera still asks


def run(*command, **options):
    options.setdefault("check", True)
    return subprocess.run([str(c) for c in command], **options)


def python312():
    if sys.version_info[:2] == (3, 12):
        return [sys.executable]
    for command in (["py", "-3.12"], ["python3.12"]):
        if shutil.which(command[0]) and run(*command, "-c", "pass", check=False, capture_output=True).returncode == 0:
            return command
    if shutil.which("uv"):
        found = run("uv", "python", "find", "3.12", check=False, capture_output=True, text=True).stdout.strip()
        if found:
            return [found]
    return None


def powershell():
    """Its full path: the Git Bash that Claude Code runs commands in does not have it on PATH."""
    return os.environ.get("SystemRoot", r"C:\Windows") + r"\System32\WindowsPowerShell\v1.0\powershell.exe"


def ports():
    """USB serial ports that look like a board, using pyserial once installed, else Windows itself."""
    if os.name != "nt":
        return []
    script = "Get-CimInstance Win32_PnPEntity | Where-Object Name -match '\\(COM\\d+\\)' | ForEach-Object { $_.Name + '|' + $_.DeviceID }"
    out = run(powershell(), "-NoProfile", "-Command", script, capture_output=True, text=True, errors="replace", check=False).stdout
    found = []
    for line in out.splitlines():
        name, _, device = line.partition("|")
        boards = [board for board, (_, ids) in BOARDS.items()
                  if any(f"VID_{v:04X}&PID_{p:04X}" in device.upper() for v, p in ids)]
        if boards:  # two boards share the ESP32-S3's own USB: ask which one it is
            found.append({"board": " or ".join(boards), "port": name.rsplit("(", 1)[-1].rstrip(")"),
                          "id": device.rsplit("\\", 1)[-1]})
    return found


def check(args):
    settings = CONFIG / "settings.json"
    text = settings.read_text(encoding="utf-8") if settings.exists() else ""
    remote = HUB / "remote.txt"
    print(json.dumps({
        "os": os.name, "python_3_12": bool(python312()), "claude": bool(shutil.which("claude")),
        "ssh": bool(shutil.which("ssh")), "installed": PYTHON.exists(), "home": str(HOME),
        "server": remote.read_text().strip() if remote.exists() else None,
        "old_manual_install": "hook.py" in text,  # hooks added by hand would run a second time beside the plugin's
        "boards_on_usb": ports()}, indent=2))


def put(name, value):
    """Change that line of raoul.env only: the rest of the file is the user's."""
    env = HUB / "raoul.env"
    lines = env.read_text(encoding="utf-8-sig").splitlines() if env.exists() else []
    lines = [x for x in lines if not x.startswith(name + "=")] + ([f"{name}={value}"] if value else [])
    env.write_text("".join(x + "\n" for x in lines), encoding="utf-8", newline="\n")


def install(args):
    python = python312()
    if not python:
        sys.exit("Python 3.12 is needed: winget install Python.Python.3.12  then run this again")
    print("[1/4] copying the hub to", HUB)
    HUB.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "hub").iterdir():
        if f.is_file() and (f.suffix in (".py", ".cmd") or f.name in ("requirements.txt", "alerts.example.json")):
            shutil.copy(f, HUB / f.name)
    shutil.copytree(ROOT / "hub" / "characters", HUB / "characters", dirs_exist_ok=True)
    if "--lang" in args:
        put("RAOUL_LANG", args[args.index("--lang") + 1])
    if "--board" in args:  # the main board; the LAFVIN needs no line
        board = args[args.index("--board") + 1]
        put("RAOUL_BOARD", "core2" if board in ("core2", "fnk0104") else None)
        put("RAOUL_USB", "s3" if board == "fnk0104" else None)
    print("[2/4] Python packages (a few minutes the first time)")
    if not PYTHON.exists():
        run(*python, "-m", "venv", HUB / ".venv")
    run(PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", HUB / "requirements.txt")
    print("[3/4] voices")
    (HUB / "voices").mkdir(exist_ok=True)
    missing = [v for v in VOICES if not (HUB / "voices" / f"{v}.onnx").exists()]
    if missing:
        run(PYTHON, "-m", "piper.download_voices", "--download-dir", HUB / "voices", *missing)
    print("[4/4] speech model")
    run(PYTHON, "-c", "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')")
    print("installed")


def flash(args):
    board, port = args[0], args[1]
    chip = BOARDS[board][0]
    image = ROOT / "web" / "firmware" / f"{board}.bin"
    if not PYTHON.exists():
        sys.exit("run 'install' first")
    esptool = [PYTHON, "-m", "esptool", "--chip", chip, "--port", port]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}  # its progress bar needs it
    if "--backup" in args:
        size = "0x1000000"
        out = HOME / f"factory-{board}-{time.strftime('%Y%m%d-%H%M%S')}.bin"
        print("saving the current firmware to", out, "(several minutes)", flush=True)
        run(*esptool, *(["--no-stub"] if board == "lafvin" else []), "read-flash", "0", size, out, env=env)
    run(*esptool, "write-flash", "0x0", image, env=env)
    print("flashed")


def allow(args):
    settings = CONFIG / "settings.json"
    data = json.loads(settings.read_text(encoding="utf-8")) if settings.exists() else {}
    backup = settings.with_name("settings.json.before-raoul")
    if settings.exists() and not backup.exists():
        shutil.copy(settings, backup)
    rules = data.setdefault("permissions", {}).setdefault("allow", [])
    if "--remove" in args:
        data["permissions"]["allow"] = [r for r in rules if r not in RULES]
    else:
        rules += [r for r in RULES if r not in rules]
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("removed" if "--remove" in args else "allowed: " + ", ".join(RULES))


def shipped(f):
    """What a server gets: code and service files, never the pairing, token or notes files beside them."""
    return f.is_file() and (f.suffix in (".py", ".sh", ".service") or f.name in ("requirements.txt", "alerts.example.json"))


def server(args):
    host, options = args[0], args[1:]
    if not PYTHON.exists():
        sys.exit("run 'install' first")
    flags = [a for a in options if a in ("--core2", "--parakeet")]
    if "--lang" in options:
        flags.append("--lang=" + options[options.index("--lang") + 1])
    if "--board" in options:
        board = options[options.index("--board") + 1]  # a server reaches it by Wi-Fi: there, an FNK0104 is a Core2
        flags.append("--board=" + ("core2" if board == "fnk0104" else board))
    pack = io.BytesIO()
    with tarfile.open(fileobj=pack, mode="w:gz") as tar:
        for folder in ("hub", "deploy"):
            for f in (ROOT / folder).iterdir():
                if shipped(f):
                    data = f.read_bytes().replace(b"\r\n", b"\n")
                    info = tarfile.TarInfo(f"{folder}/{f.name}")
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
        tar.add(ROOT / "hub" / "characters", "hub/characters")
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host]
    run(*ssh, "rm -rf ~/raoul-src && mkdir -p ~/raoul-src && tar -xzf - -C ~/raoul-src", input=pack.getvalue())
    run(*ssh, "bash -lc 'bash ~/raoul-src/deploy/install-server.sh " + " ".join(flags) + "'")
    run(PYTHON, HUB / "hubctl.py", "server", host)


def remove(args):
    allow(["--remove"])
    if PYTHON.exists():
        run(PYTHON, HUB / "hubctl.py", "quit", check=False)
    if "--files" in args:
        shutil.rmtree(HOME, ignore_errors=True)
        print("removed", HOME)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True, errors="replace")
    commands = {"check": check, "install": install, "flash": flash, "allow": allow, "server": server, "remove": remove}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]](sys.argv[2:])
