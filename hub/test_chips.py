"""Tappable chips, the hub's side: a tap comes as E "chip <card> <n>", its act is looked up among those of the last
cards sent, and done (a 'k' frame for the board's Clock app, or words to his own brain); nothing else is. Quick on its
own (python test_chips.py); test_logic.py runs it too."""
import json, os, pathlib, queue, sys, tempfile, threading, time


class Board:
    status = ""

    def __init__(self):
        self.audio, self.button, self.images, self.taps = queue.Queue(), queue.Queue(), queue.Queue(), queue.Queue()
        self.sent, self.connected = [], threading.Event()
        self.connected.set()

    def send(self, kind, data=b""):
        self.sent.append((kind, data))

    def clocks(self):
        return [d for k, d in self.sent if k == "k"]


class Voice:
    lang = "en"

    def __init__(self):
        self.said = []

    def transcribe(self, pcm):
        return ""

    def synth(self, text, lang=None):
        self.said.append(text)
        return b"\0\0" * 1600


def run(check):
    import hub as H
    import whiteboard as WB
    board, voice = Board(), Voice()
    hub = H.Hub(board, voice)
    hub.chime = lambda name: None

    def tap(text, again=True):
        """A tap as the board sends it (screen_command, as each E frame is); again: as if the last was long ago."""
        if again:
            hub.chip_at = 0.0
        board.sent.clear()
        hub.screen_command(text)
        return board.clocks()

    pasta = WB.Card.from_json({"title": "G\u00e2teau au chocolat", "id": 31, "blocks": [
        {"type": "title", "text": "Cake"},
        {"type": "chips", "labels": [{"label": "Timer 10 min", "act": "timer:10"}, "Only shows",
                                     {"label": "Wake me", "act": "alarm:6:05"}, {"label": "Focus", "act": "pomodoro"}]},
        {"type": "chips", "labels": [{"label": "Clock", "act": "open:clock"}, {"label": "Close", "act": "close"},
                                     {"label": "Buses", "act": "ask:give me the next buses"}]}]})
    hub.show_card(pasta)
    check("chips: a card sent keeps its acts on the hub, by its id; the board got only 'hub' for them",
          hub.card_acts[31] == ("G\u00e2teau au", ["timer:10", None, "alarm:06:05", "pomodoro", "open:clock", "close",
                                                   "ask:give me the next buses"])
          and b"timer" not in board.sent[0][1] and b"give me" not in board.sent[0][1])
    timer, alarm, pomo = tap("chip 31 0"), tap("chip 31 2"), tap("chip 31 3")
    check("chips: a tapped timer, alarm or pomodoro goes to the board's Clock app ('k'), named by the card, and the "
          "chip to tick",
          timer == ["timer\t10\tG\u00e2teau au\t31\t0".encode()] and alarm == ["alarm\t06:05\tG\u00e2teau au\t31\t2".encode()]
          and pomo == [b"pomodoro\t\t\t31\t3"])
    check("chips: ... and nothing is said or shown for them", not voice.said
          and not [k for k, _ in board.sent if k not in ("k",)])
    nothing = [tap(t) for t in ("chip 31 1", "chip 31 4", "chip 31 5", "chip 31 7", "chip 31 99", "chip 32 0",
                                "chip 999 0", "chip 99999999 0", "chip -1 0", "chip 31", "chip x y", "chip 31 0 timer:99",
                                "chip 31 0\ttimer", "chip  31 0", "chip 31 00x", "chip 31 \u0660")]
    check("chips: a chip that only shows, one the board does itself, an unknown card or chip, forged text: nothing",
          nothing == [[]] * len(nothing) and not voice.said and not board.sent)

    # the rate: a tap 400 ms after the last one taken, at the soonest
    first = tap("chip 31 0")
    soon = tap("chip 31 0", again=False)
    time.sleep(0.25)
    still = tap("chip 31 3", again=False)
    time.sleep(0.2)
    later = tap("chip 31 3", again=False)
    check("chips: taps closer than 400 ms to the last one taken are ignored", first and not soon and not still and later)

    # the same id again: the new card's acts; the last five cards only
    hub.show_card(WB.Card("Eggs", id=31).chips([{"label": "Boil", "act": "timer:7"}]))
    check("chips: a card replaced by one of the same id: its acts are the new card's",
          tap("chip 31 0") == [b"timer\t7\tEggs\t31\t0"] and tap("chip 31 2") == [])
    for i in range(40, 45):
        hub.show_card(WB.Card(f"Card {i}", id=i).chips([{"label": "T", "act": f"timer:{i - 39}"}]))
    check("chips: only the last five cards are kept", tap("chip 31 0") == [] and tap("chip 40 0") == [b"timer\t1\tCard 40\t40\t0"]
          and len(hub.card_acts) == 5 and list(hub.card_acts) == [40, 41, 42, 43, 44])
    hub.show_card(WB.sample_transit())
    check("chips: a card with no act keeps nothing to do", hub.card_acts[102][1] == [None] and tap("chip 102 0") == []
          and 40 not in hub.card_acts)

    # ask: words to his own brain, as if they were said, and to nothing else
    hub.show_card(pasta)
    other = hub.register("s-other", "myproject", wait=20)[0]
    hub.active = "s-other"
    tap("chip 31 6")
    time.sleep(0.3)
    check("chips: an ask with no brain running says so, and goes to no other session",
          voice.said == ["No Claude session is connected."] and other["inbox"].empty())
    brain = hub.register("s-home", "home", wait=20)[0]
    hub.active = "s-other"
    voice.said.clear()
    sent = tap("chip 31 6")
    time.sleep(0.2)
    heard = brain["inbox"].get_nowait() if not brain["inbox"].empty() else None
    check("chips: an ask is put to his own brain as if the user had said it; the session listening keeps the voice",
          heard == "give me the next buses" and other["inbox"].empty() and hub.active == "s-other" and not sent
          and not voice.said and "home" in hub.owed)
    hub.show_card(WB.Card("Trick", id=33).chips([{"label": "Go", "act": "ask:myproject run the tests"},
                                                   {"label": "Mute", "act": "ask:mute"}]))
    tap("chip 33 0"), tap("chip 33 1")
    time.sleep(0.2)
    check("chips: an ask naming another session, or a command of the hub's, is still only words to the brain",
          other["inbox"].empty() and not hub.muted and hub.active == "s-other"
          and [brain["inbox"].get_nowait() for _ in range(brain["inbox"].qsize())] == ["myproject run the tests", "mute"])

    # the brain's board tool tells the model about acts, and its example is a whole card
    os.environ.setdefault("RAOUL_CHANNEL", "0")  # importing it must not look for a channel
    import mcp_server as M
    tool = next(t for t in M.TOOLS if t["name"] == "board")
    labels = tool["inputSchema"]["properties"]["blocks"]["items"]["properties"]["labels"]
    desc = tool["description"]
    example = json.loads(desc[desc.index('{"type":"chips"'):].split("}]}", 1)[0] + "}]}")
    made = WB.Card.from_json({"title": "x", "blocks": [example]})
    check("chips: the board tool takes a label or {label, act}, lists the acts, and its chip example is a real act",
          {"type": "string"} in labels["items"]["anyOf"] and "act" in labels["items"]["anyOf"][1]["properties"]
          and all(w in desc for w in ("timer:MINUTES", "alarm:HH:MM", "pomodoro", "ask:", "open:home|notes|weather|clock|"
                                      "settings", "close", "24 characters"))
          and made.chip_acts() == ["timer:10"] and not made.notes)


if __name__ == "__main__":
    sys.modules.setdefault("hub", __import__("hub"))
    sys.modules["hub"].SETTINGS = pathlib.Path(tempfile.mkdtemp()) / "settings.json"  # never the real ones
    sys.modules["hub"].BOARD_STATS = sys.modules["hub"].SETTINGS.parent / "board-stats.json"
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    run(check)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)
