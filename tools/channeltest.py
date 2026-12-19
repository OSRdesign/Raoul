"""End to end: a real Claude Code session hears an utterance through the channel and answers aloud.

Needs the hub started with RAOUL_TEST=1. Drives Claude Code in a pseudo terminal and then closes it.
"""
import pathlib, re, sys, threading, time

import winpty

HUB = pathlib.Path(__file__).resolve().parent.parent / "hub"
sys.path.insert(0, str(HUB))
import hubctl as h

screen = []


def clean():
    return re.sub(r"\x1b\][^\x07]*\x07|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b.", " ", "".join(screen))


p = winpty.PtyProcess.spawn(
    rf"C:\Windows\System32\cmd.exe /c {HUB}\raoul-claude.cmd --model haiku",
    cwd=str(HUB), dimensions=(40, 140))


def read():
    while p.isalive():
        try:
            screen.append(p.read(4096))
        except EOFError:
            return


threading.Thread(target=read, daemon=True).start()
ok, pressed, start = False, 0, time.time()
try:
    while time.time() - start < 60:  # accept the start-up questions until the session is listening
        time.sleep(3)
        tail = re.sub(r"\s+", "", clean()[-2500:]).lower()
        if pressed and any(s["hearing"] and s["name"] == "RAOUL" for s in h.post("/status")["sessions"]):
            break
        if pressed < 4 and ("entertoconfirm" in tail or "localdevelopment" in tail or "trustthisfolder" in tail):
            p.write("\r")
            pressed += 1
            screen.append("\n[pressed enter]\n")
    print("listening sessions:", h.post("/status")["sessions"])
    time.sleep(3)
    print("routed to:", h.post("/inject", {"text": "What is two plus three? Answer in one short sentence."}))
    sent = time.time()
    while time.time() - sent < 60:
        time.sleep(2)
        log = open(HUB / "hub.log", errors="replace").read()
        if "said:" in log:
            ok = True
            time.sleep(4)
            break
finally:
    p.terminate(force=True)
print("RESULT:", "Claude answered aloud" if ok else "no spoken answer")
print("\n".join(l for l in open(HUB / "hub.log", errors="replace").read().splitlines() if l.startswith(("said:", "heard"))))
if not ok:
    open("channel_screen.txt", "w", encoding="utf-8").write(re.sub(r"\s{2,}", "  ", clean()))
