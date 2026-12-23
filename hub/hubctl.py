"""Control the hub:  hubctl.py start | quit | status | screen | link | approve on|off
    hubctl.py character [NAME] [--core2]    who is on the screen; without a name, lists them
    hubctl.py demo [swarm|stop] [--core2]   made-up sessions on a touch board's rows, to try its swarm
    hubctl.py board preview recipe|transit|notes|chips [out.png]   draw a sample whiteboard card here, no hub needed
    hubctl.py board demo [recipe|transit|notes|picture|chips|all] [--core2]   a sample card on the touch board (all: 4 s apart)
    hubctl.py board json FILE [--core2]     a card of your own on the touch board: {"title": ..., "blocks": [...]}
    hubctl.py board stats [--core2]         how often the brain's answers used the board (counts, never words)
    hubctl.py shots goto PAGE [--core2]     screenshots: a -DRAOUL_SHOTS firmware goes to that screen (home1, home2,
                                            face, shade, clock-alarms, alarm-edit, clock-timer, clock-stopwatch,
                                            stopwatch-run, clock-pomodoro, settings, board-list, notes, weather,
                                            home-tiles, close); the hub must run with RAOUL_SHOTS=1
    hubctl.py shots seed [--core2]          made-up Clock data for them: two alarms and a 10-minute timer
    hubctl.py shots clock ACT [LABEL] [--core2]   one more: timer:N, alarm:HH:MM or pomodoro
    hubctl.py server HOST    use the hub installed on that machine (an ssh host), see deploy/install-server.sh
    hubctl.py server --off   run the hub on this PC again"""
import json, os, pathlib, signal, socket, subprocess, sys, time, urllib.request

HERE = pathlib.Path(__file__).parent
SHOTS_SEED = [("alarm:07:30", "Wake up"), ("alarm:14:00", "Meeting"), ("timer:10", "")]  # hubctl.py shots seed


def post(path, body=None, timeout=10, port=8765):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body or {}).encode(),
                                 {"X-Raoul-Token": (HERE / "token").read_text()})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        return json.load(r)


def running():
    try:  # only whether it is there: a hub busy with a slow link is still running
        socket.create_connection(("127.0.0.1", 8765), timeout=1).close()
        return True
    except OSError:
        return False


# Raoul may live on another machine: remote.txt names it (an ssh host), and this PC only keeps a tunnel to it.
REMOTE = (HERE / "remote.txt").read_text().strip() if (HERE / "remote.txt").exists() else ""
UNITS = "raoul-hub raoul-brain raoul2-hub raoul2-brain"  # raoul2: the Core2


def systemctl(verb):
    # only the services installed there: with one board there is no raoul2
    command = f"for u in {UNITS}; do [ -f ~/.config/systemd/user/$u.service ] && systemctl --user {verb} $u || true; done"
    return subprocess.run(["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", REMOTE, command],
                          creationflags=0x08000000, timeout=60).returncode == 0


def use_server(host):
    """From now on the hub lives on HOST. This PC needs its token, to talk to it through the tunnel."""
    if host == "--off":
        (HERE / "remote.txt").unlink(missing_ok=True)
        return print("the hub runs on this PC again")
    got = subprocess.run(["scp", "-q", "-o", "ConnectTimeout=5", f"{host}:raoul-hub/token", str(HERE / "token")])
    if got.returncode:
        return print(f"could not fetch the token: is the server installed, and does 'ssh {host}' work without a password?")
    (HERE / "remote.txt").write_text(host)
    print(f"the hub is now {host}: run  hubctl.py start")


def start_remote():
    if not systemctl("start"):
        return print(f"cannot reach {REMOTE}: Raoul is not available")
    if not running():
        tunnel = subprocess.Popen(
            ["ssh", "-N", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
             "-L", "127.0.0.1:8765:127.0.0.1:8765", "-L", "127.0.0.1:8767:127.0.0.1:8767", REMOTE], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=0x08000000 | 0x00000200)
        (HERE / "tunnel.pid").write_text(str(tunnel.pid))
    for _ in range(40):
        time.sleep(1)
        try:
            post("/status", timeout=3)
            return print(f"started on {REMOTE}")
        except OSError:
            pass
    print(f"no answer from {REMOTE}; check: ssh {REMOTE} journalctl --user -u raoul-hub")


def is_ssh(pid):
    """A number left in tunnel.pid may belong to another program by now (after a restart of the PC)."""
    tasklist = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32\tasklist.exe"
    out = subprocess.run([tasklist, "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         errors="replace", creationflags=0x08000000, timeout=30).stdout
    return out.lower().startswith('"ssh.exe"')


def quit_remote():
    stopped = systemctl("stop")
    pid = HERE / "tunnel.pid"
    if pid.exists():
        try:
            number = int(pid.read_text())
            if is_ssh(number):
                os.kill(number, signal.SIGTERM)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # already gone
        pid.unlink()
    print("stopped" if stopped else f"could not reach {REMOTE}: Raoul may still be listening there")


def settings():
    """raoul.env: NAME=value lines (RAOUL_LANG=en...), as the services on a server read them."""
    file = HERE / "raoul.env"
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return dict(x.split("=", 1) for x in lines if "=" in x and not x.startswith("#"))


def start():
    if REMOTE:
        return start_remote()
    if running():
        return print("already running")
    log = open(HERE / "hub.log", "w")
    exe = HERE / ".venv" / "Scripts" / "python.exe"
    hub = subprocess.Popen([str(exe), "-u", str(HERE / "hub.py")], cwd=HERE, stdin=subprocess.DEVNULL, stdout=log,
                     stderr=subprocess.STDOUT, creationflags=0x08000000 | 0x00000200,  # its own hidden console: no window
                     env={**os.environ, **settings(), "FOR_DISABLE_CONSOLE_CTRL_HANDLER": "1"})
    for _ in range(300):  # a minute at most
        time.sleep(0.2)
        gone = hub.poll() is not None  # asked before reading, so its last words are not missed
        if "hub ready" in (HERE / "hub.log").read_text(errors="replace"):
            return print("started")
        if gone:
            break
    print("did not start; see hub.log")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "server" and len(sys.argv) > 2:
        use_server(sys.argv[2])
    elif cmd == "start":
        start()
    elif cmd == "status":
        print("running" if running() else "stopped")
    elif cmd == "quit" and REMOTE:
        quit_remote()
    elif cmd == "board" and sys.argv[2:3] == ["preview"]:  # drawn on this PC: works with the hub stopped
        import whiteboard
        name = sys.argv[3] if len(sys.argv) > 3 else "recipe"
        if name not in whiteboard.SAMPLES:
            sys.exit(f"no sample {name!r}: {' | '.join(whiteboard.SAMPLES)}")
        out = pathlib.Path(sys.argv[4] if len(sys.argv) > 4 else HERE / f"board-{name}.png").resolve()
        card = whiteboard.SAMPLES[name]()
        card.preview_sheet(out)
        print(out, f"({len(card.encode())} bytes, {len(card.scrolls())} screens)")
        for note in card.notes:
            print("  note:", note)
    elif not running():
        print("stopped")
    elif cmd == "quit":
        post("/quit")
        time.sleep(1.5)
        print("still running" if running() else "stopped")
    elif cmd == "character":
        names = [x for x in sys.argv[2:] if not x.startswith("--")]
        r = post("/character", {"name": names[0] if names else ""}, port=8767 if "--core2" in sys.argv else 8765)
        print("now:", r["character"])
        for key, about in r["all"].items():
            print(f"  {key:8} {about}")
    elif cmd == "link":
        s = post("/status")
        print(s["link"] or "board not reachable", "|", s["device"])
    elif cmd == "update":  # run where the hub runs; the path is a firmware.bin there
        def up():
            status = post("/status")["device"]
            return int(status.split(" up=")[1].split()[0]) if " up=" in status else -1

        before = up()
        print(post("/update", {"session": "hubctl", "name": "hubctl",
                               "path": str(pathlib.Path(sys.argv[2]).resolve())}, 180))
        for _ in range(90):
            time.sleep(1)
            now = up()
            if 0 <= now < before:
                print("updated: the board restarted", post("/status")["device"].split(" p12")[0])
                break
        else:
            print("the board did not restart:", post("/status")["device"])
    elif cmd == "approve":
        on = sys.argv[2:] == ["on"]
        flag = HERE / "approve.on"
        flag.write_text("") if on else flag.unlink(missing_ok=True)
        post("/approve", {"on": on})
        print("button approvals", "on" if on else "off")
    elif cmd == "screen":
        print(post("/screen")["path"])
    elif cmd == "demo":  # made-up sessions on the touch board's rows for about 75 s; "demo stop" ends them
        names = [x for x in sys.argv[2:] if not x.startswith("--")]
        r = post("/demo", {"scenario": names[0] if names else "swarm"}, port=8767 if "--core2" in sys.argv else 8765)
        print("demo stopped" if r["demo"] == "stop" else "demo started: about 75 s")
    elif cmd == "shots":  # screenshots of a touch board: a -DRAOUL_SHOTS firmware, the hub started with RAOUL_SHOTS=1
        args = [x for x in sys.argv[2:] if not x.startswith("--")]
        if args[:1] == ["goto"] and len(args) == 2:
            bodies = [{"page": args[1]}]
        elif args == ["seed"]:
            bodies = [{"clock": act, "label": label} for act, label in SHOTS_SEED]
        elif args[:1] == ["clock"] and len(args) in (2, 3):
            bodies = [{"clock": args[1], "label": args[2] if len(args) == 3 else ""}]
        else:
            sys.exit("hubctl.py shots goto PAGE | shots seed | shots clock timer:N|alarm:HH:MM|pomodoro [LABEL]")
        for body in bodies:
            try:
                r = post("/nav", body, port=8767 if "--core2" in sys.argv else 8765)
            except urllib.error.HTTPError as e:
                sys.exit(json.load(e).get("error", str(e)))
            print("sent:", r.get("page") or f"{r['clock']} {r['label']}".strip())
    elif cmd == "board":  # a whiteboard card on the touch board: a sample, or a card's JSON from a file
        args = [x for x in sys.argv[2:] if not x.startswith("--")]
        if args == ["stats"]:  # how often his own brain's answers used the board (counts only, never words)
            port = 8767 if "--core2" in sys.argv else 8765
            req = urllib.request.Request(f"http://127.0.0.1:{port}/stats/board",
                                         headers={"X-Raoul-Token": (HERE / "token").read_text()})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=10) as r:
                s = json.load(r)
            pct = lambda x: "-" if x is None else f"{x * 100:.0f}%"
            print(f"{'turns':14} {'with board':>10} {'rate':>6}")
            print(f"{'all':14} {s['with_board']:>4} / {s['turns']:<4} {pct(s['rate']):>6}")
            print(f"{'last ' + str(s['last']['turns']):14} {s['last']['with_board']:>4} / {s['last']['turns']:<4} "
                  f"{pct(s['last']['rate']):>6}")
            for b, v in s["by_length"].items():
                print(f"{b + ' words':14} {v['with_board']:>4} / {v['turns']:<4} {pct(v['rate']):>6}")
            print(f"pictures: {s['pictures']}" + ("  (a turn is still open)" if s.get("open") else ""))
            sys.exit(0)
        if args[:1] == ["json"] and len(args) == 2:
            bodies = [(args[1], {"card": json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))})]
        elif args[:1] == ["demo"] and len(args) <= 2:
            names = ["recipe", "transit", "notes"] if args[1:] in ([], ["all"]) else args[1:]
            bodies = [(name, {"sample": name}) for name in names]
        else:
            sys.exit("hubctl.py board demo [recipe|transit|notes|picture|chips|all] | board json FILE | board preview NAME")
        for i, (name, body) in enumerate(bodies):
            if i:
                time.sleep(4)
            try:
                r = post("/board", body, timeout=30, port=8767 if "--core2" in sys.argv else 8765)
            except urllib.error.HTTPError as e:
                sys.exit(f"{name}: {json.load(e).get('error', e)}")
            print(f"{name}: card {r['id']}, {r['bytes']} bytes")
            for note in r["notes"]:
                print("  note:", note)
