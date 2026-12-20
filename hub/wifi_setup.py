"""Put Raoul on your Wi-Fi. Run with the board plugged in by USB; it tests itself at the end.

    wifi_setup.py            ask for the network and password
    wifi_setup.py --forget   remove Wi-Fi from the board and this PC

The password goes over the USB cable to the board and is not kept on this PC.
"""
import builtins, getpass, json, os, pathlib, queue, re, secrets, subprocess, sys, time

import hubctl
import wifilink


LOG = pathlib.Path(__file__).parent / "wifi_setup.log"  # results only, never the password


def print(*args, **kwargs):
    builtins.print(*args, **kwargs)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(" ".join(map(str, args)) + kwargs.get("end", "\n"))


def current_ssid():
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                             errors="replace", timeout=10).stdout
        found = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
        return found.group(1).strip() if found else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def hello(board, timeout=3):
    while not board.hello.empty():
        board.hello.get()
    board.send("?")
    try:
        return board.hello.get(timeout=timeout)
    except queue.Empty:
        return ""


def main():
    if os.environ.get("RAOUL_BOARD") == "core2" and hubctl.settings().get("RAOUL_USB"):
        os.environ.setdefault("RAOUL_USB", hubctl.settings()["RAOUL_USB"])  # an FNK0104: not the Core2's serial chip
    # a hub on this PC that serves this same board holds its cable; any other is left alone
    same = (os.environ.get("RAOUL_BOARD") == "core2") == (hubctl.settings().get("RAOUL_BOARD") == "core2")
    was_running = same and not hubctl.REMOTE and hubctl.running()
    try:
        setup(was_running)
    finally:  # leave Raoul as he was, on whichever link works
        os.environ.pop("RAOUL_LINK", None)
        if was_running and not hubctl.running():
            hubctl.start()


def setup(was_running):
    LOG.write_text("", encoding="utf-8")
    forget = "--forget" in sys.argv
    ssid = password = ""
    if not forget:
        guess = current_ssid()
        print("Raoul uses 2.4 GHz Wi-Fi only (a network name ending in -5G will not work).")
        ssid = input(f"Wi-Fi name [{guess}]: " if guess else "Wi-Fi name: ").strip() or guess
        password = getpass.getpass("Wi-Fi password (nothing shows while you type): ")
        if not ssid or "\t" in ssid + password:
            return print("Nothing done.")

    if was_running:
        print("Pausing Raoul...")
        hubctl.post("/quit")
        time.sleep(3)
    os.environ["RAOUL_LINK"] = "usb"
    from hub import Board

    board = Board()
    try:
        if not board.connected.wait(10):
            return print("Plug the board into this PC with its USB cable, then run this again.")
        time.sleep(1)
        token = secrets.token_hex(32)
        board.send("W", f"{ssid}\t{password}\t{token}".encode())
        if forget:
            wifilink.FILE.unlink(missing_ok=True)
            if hubctl.REMOTE:  # the hub runs there and has its own copy of the pairing
                gone = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", hubctl.REMOTE,
                                       f"rm -f raoul-hub/{wifilink.FILE.name}"], timeout=60).returncode == 0
                if not gone:
                    return print(f"Wi-Fi removed from the board and this PC, but NOT from {hubctl.REMOTE}: could not "
                                 f"reach it. Delete raoul-hub/{wifilink.FILE.name} there.")
            return print("Wi-Fi removed.")
        print("Connecting", end="", flush=True)
        ip, deadline = None, time.time() + 30
        while time.time() < deadline and not ip:
            time.sleep(2)
            print(".", end="", flush=True)
            found = re.search(r"wifi=(\d+\.\d+\.\d+\.\d+) rssi=(-?\d+)", hello(board))
            if found:
                ip, rssi = found.group(1), int(found.group(2))
        print()
        if not ip:
            return print("The board could not join. Check the name and password, and that the network is 2.4 GHz.")
        print(f"On the network at {ip}, signal {rssi} dBm" + (" (weak: move it closer to the router)" if rssi < -72 else ""))
        wifilink.FILE.write_text(json.dumps({"token": token, "ip": ip}))
        if hubctl.REMOTE:  # the hub runs there: it needs the pairing
            sent = subprocess.run(["scp", "-q", str(wifilink.FILE), f"{hubctl.REMOTE}:raoul-hub/{wifilink.FILE.name}"],
                                  timeout=60).returncode == 0
            print(f"Pairing {'copied to ' + hubctl.REMOTE if sent else 'NOT copied: could not reach ' + hubctl.REMOTE}")
    finally:
        board.close()

    time.sleep(2)
    link = None
    for _ in range(5):
        link = wifilink.connect()
        if link:
            break
        time.sleep(2)
    if not link:
        return print("The board joined, but this PC cannot reach it. Is the PC on the same network (not a guest one)?")
    wait = time.time() + 10
    while not link.read() and time.time() < wait:  # count from the first sound that arrives
        pass
    received, start = 0, time.time()
    while time.time() - start < 3:
        received += len(link.read())
    link.close()
    rate = received / 3 / 1000
    verdict = "OK" if rate > 24 else "is SLOW (move closer to the router)"
    print(f"Wi-Fi link {verdict}: {rate:.0f} kB/s from the microphone (32 is full rate).")
    print("Unplug the USB cable (or use a charger) and Raoul switches to Wi-Fi by itself.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nNothing done.")
