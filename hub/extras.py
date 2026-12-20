"""What Raoul says without being asked: timers and reminders, and alerts from Home Assistant.

alerts.json (same folder, yours to edit) is read again at every check.
"""
import json, os, pathlib, re, threading, time, urllib.request

HERE = pathlib.Path(__file__).parent
CORE2 = os.environ.get("RAOUL_BOARD") == "core2"
TIMERS = HERE / ("timers-core2.json" if CORE2 else "timers.json")
ALERTS = HERE / "alerts.json"
DEFAULTS = {
    "quiet_from": "22:00",
    "quiet_to": "07:00",
    "rules": [],  # yours: see alerts.example.json
}


def quiet(now, start, end):
    """Is "HH:MM" now inside the quiet hours, which may run past midnight?"""
    return (start <= now < end) if start <= end else (now >= start or now < end)


def parse_when(text, now=None):
    """Seconds as a number, or a time of day as HH:MM (tomorrow if already past). Returns the moment, or None."""
    now = time.time() if now is None else now
    text = text.strip()
    if re.fullmatch(r"\d{1,6}", text):
        return now + int(text) if 0 < int(text) <= 7 * 86400 else None
    m = re.fullmatch(r"([01]?\d|2[0-3])[:h]([0-5]\d)", text)
    if not m:
        return None
    day = time.localtime(now)
    at = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, int(m[1]), int(m[2]), 0, 0, 0, -1))
    return at if at > now else at + 86400


def clock(seconds):
    s = max(0, int(seconds + 0.99))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


class Timers:
    def __init__(self, path=TIMERS):
        self.path, self.lock = path, threading.Lock()
        try:
            self.items = json.loads(path.read_text(encoding="utf-8"))  # [[moment, label]]
        except (OSError, ValueError):
            self.items = []

    def _save(self):
        self.items.sort()
        self.path.write_text(json.dumps(self.items), encoding="utf-8")

    def add(self, when, label):
        at = parse_when(when)
        if at is None:
            return False
        with self.lock:
            self.items = self.items[:19] + [[at, label.strip()[:60]]]
            self._save()
        return True

    def cancel(self, words):
        """Drop the timers whose label has all these words; all of them for "all" or nothing."""
        words = [w for w in words.lower().split() if w not in ("all", "tout", "tous")]
        with self.lock:
            self.items = [t for t in self.items if not all(w in t[1].lower() for w in words)]
            self._save()

    def next(self):
        return self.items[0] if self.items else None

    def due(self):
        with self.lock:
            done = [t for t in self.items if t[0] <= time.time()]
            if done:
                self.items = [t for t in self.items if t not in done]
                self._save()
        return done


class Alerts:
    """Decides what is worth saying. read() returns {name or entity_id: state} from Home Assistant."""

    def __init__(self, read, path=ALERTS):
        self.read, self.path = read, path
        self.since, self.said = {}, {}  # per sensor: when it went wrong, when last announced
        if not path.exists():
            path.write_text(json.dumps(DEFAULTS, indent=2, ensure_ascii=False), encoding="utf-8")

    def check(self, now=None):
        now = time.time() if now is None else now
        config = json.loads(self.path.read_text(encoding="utf-8"))
        if not config["rules"]:
            return []  # nothing to watch: do not ask the house for all it knows
        states, out = self.read(), []
        night = quiet(time.strftime("%H:%M", time.localtime(now)), config["quiet_from"], config["quiet_to"])
        for rule in config["rules"]:
            name = rule["sensor"]
            raw = str(states.get(name.lower(), ""))
            try:
                value = float(raw)
                wrong = ("above" in rule and value > rule["above"]) or ("below" in rule and value < rule["below"])
            except ValueError:
                wrong = "is" in rule and raw.lower() == str(rule["is"]).lower()
            if not wrong:
                self.since.pop(name, None)
                self.said.pop(name, None)
                continue
            since = self.since.setdefault(name, now)
            if now - since < rule.get("for_minutes", 0) * 60 or (night and not rule.get("urgent")):
                continue
            if name in self.said and now - self.said[name] < rule.get("repeat_minutes", 120) * 60:
                continue
            self.said[name] = now
            out.append((rule, raw))
        return out


def home_states():
    ha = json.loads((HERE / "ha.json").read_text())
    req = urllib.request.Request(ha["url"] + "/api/states", headers={"Authorization": "Bearer " + ha["token"]})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=15) as r:
        states = json.load(r)
    out = {}
    for s in states:
        out[s["entity_id"].lower()] = s["state"]
        out[str(s["attributes"].get("friendly_name", "")).lower()] = s["state"]
    return out


def first_raoul_is_there():
    try:
        req = urllib.request.Request("http://127.0.0.1:8765/status", b"{}", {"X-Raoul-Token": (HERE / "token").read_text()})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
            return bool(json.load(r)["board"])
    except (OSError, ValueError, KeyError):
        return False


def watch(hub):
    """Run beside the hub: ring due timers, and check the house once a minute."""
    alerts = Alerts(home_states) if (HERE / "ha.json").exists() else None
    checked = 0.0
    while not hub.quit.is_set():
        time.sleep(1)
        try:
            for _, label in hub.timers.due():
                hub.announce(f"C'est l'heure : {label}." if hub.voice.lang == "fr" else f"Time is up: {label}.",
                             ("info", "0:00", label), times=2)
            # the second Raoul only speaks up about the house when the first one is away
            if alerts and time.time() - checked > 60 and hub.board.connected.is_set():
                checked = time.time()
                if not (CORE2 and os.environ.get("RAOUL_PORT", "8765") != "8765" and first_raoul_is_there()):
                    for rule, raw in alerts.check():
                        hub.announce(rule["say"].format(value=raw.replace(".", ",")),
                                     (rule.get("icon", "info"), raw + rule.get("unit", ""), rule.get("label", rule["sensor"])))
        except Exception as e:  # a bad rule or an unreachable house must not stop the timers
            print("watch:", type(e).__name__, e, flush=True)
