"""Walk the running hub through its screens and save one contact sheet (tour.png)."""
import io, pathlib, sys, threading, time

from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "hub"))
import hubctl as h

shots = []


def shot():
    time.sleep(0.05)
    path = h.post("/screen", timeout=30)["path"]
    shots.append(Image.open(io.BytesIO(open(path, "rb").read())).convert("RGB"))


def ev(name, sid="t1", **k):
    h.post("/event", dict(hook_event_name=name, session_id=sid, cwd="C:/projects/weather station", **k))


def ask(command):
    out = {}
    t = threading.Thread(target=lambda: out.update(h.post("/permission", {
        "tool_name": "Bash", "tool_input": {"command": command}, "cwd": "C:/projects/weather"}, 30)))
    t.start()
    return t, out


def bg(path, body, timeout=60):
    t = threading.Thread(target=h.post, args=(path, dict(session="t2", name="RAOUL", **body), timeout))
    t.start()
    return t


time.sleep(5)
shot()                                   # idle (a clap loop would show here)
ev("UserPromptSubmit"); time.sleep(0.8); shot()
ev("PreToolUse", tool_name="Bash", tool_input={"description": "Build the firmware"}); time.sleep(1); shot()
ev("Stop"); time.sleep(1); shot()
ev("SessionEnd")
t = bg("/say", {"text": "Bonjour ! Je suis Raoul. Je peux entendre, voir et parler avec toi.", "lang": "fr"})
time.sleep(3.0); shot()
t.join(); time.sleep(1.5); shot()        # your turn
h.post("/show", {"session": "t2", "title": "Listening", "body": "release to send", "mood": "listen"})
time.sleep(9); h.post("/show", {"session": "t2", "title": "Listening", "body": "release to send", "mood": "listen"})
time.sleep(0.5); shot()
t, out = ask("git push origin main"); time.sleep(4); shot(); t.join(); print("permission without a press:", out)
t = bg("/see", {}); time.sleep(1.2); shot(); t.join(); time.sleep(2); shot()
h.post("/show", {"session": "t2", "title": "Party!", "mood": "party"}); time.sleep(0.6); shot()

cols = 4
sheet = Image.new("RGB", (cols * 248, -(-len(shots) // cols) * 288), (70, 70, 70))
for i, im in enumerate(shots):
    sheet.paste(im, (i % cols * 248 + 4, i // cols * 288 + 4))
sheet.save("tour.png")
print(len(shots), "screens")
