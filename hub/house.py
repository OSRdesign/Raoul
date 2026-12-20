"""What a touch board shows of the house: tiles from Home Assistant, and the weather on the clock.

tiles.json (same folder, optional): up to six entity ids or names, e.g. ["light.salon", "Cuisine"]. Raoul writes it when
you say "add the kitchen light to the home screen" or "remove the fridge from the home screen"; you can edit it too.
Without it, the first lights and switches that answer, then temperature sensors.

The weather is off unless raoul.env has RAOUL_WEATHER=1: it asks open-meteo.com, which is told the home's position
(from Home Assistant) rounded to about 10 km. Nothing else leaves the house.
"""
import json, os, pathlib, re, threading, time, urllib.request

HERE = pathlib.Path(__file__).parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SKY = {  # WMO weather codes, in English and French
    0: ("Clear", "Dégagé"), 1: ("Mostly clear", "Peu nuageux"), 2: ("Partly cloudy", "Éclaircies"), 3: ("Cloudy", "Couvert"),
    45: ("Fog", "Brouillard"), 48: ("Fog", "Brouillard"), 51: ("Drizzle", "Bruine"), 53: ("Drizzle", "Bruine"),
    55: ("Drizzle", "Bruine"), 56: ("Freezing drizzle", "Bruine verglaçante"), 57: ("Freezing drizzle", "Bruine verglaçante"),
    61: ("Rain", "Pluie"), 63: ("Rain", "Pluie"), 65: ("Heavy rain", "Forte pluie"), 66: ("Freezing rain", "Pluie verglaçante"),
    67: ("Freezing rain", "Pluie verglaçante"), 71: ("Snow", "Neige"), 73: ("Snow", "Neige"), 75: ("Heavy snow", "Forte neige"),
    77: ("Snow grains", "Grésil"), 80: ("Showers", "Averses"), 81: ("Showers", "Averses"), 82: ("Heavy showers", "Fortes averses"),
    85: ("Snow showers", "Averses de neige"), 86: ("Snow showers", "Averses de neige"), 95: ("Storm", "Orage"),
    96: ("Storm", "Orage"), 99: ("Storm", "Orage"),
}
TOGGLES, PRESSES = ("light", "switch", "input_boolean", "fan"), ("scene", "script", "button")


class House:
    def __init__(self, path=HERE / "ha.json", tiles=HERE / "tiles.json"):
        self.path, self.wanted = path, tiles
        self.states, self.sky, self.lock = [], None, threading.Lock()
        self.weather_on = os.environ.get("RAOUL_WEATHER") == "1"
        self.woken = threading.Event()
        threading.Thread(target=self._poll, daemon=True).start()

    def _call(self, path, body=None):
        ha = json.loads(self.path.read_text())
        req = urllib.request.Request(ha["url"] + path, json.dumps(body).encode() if body is not None else None,
                                     {"Authorization": "Bearer " + ha["token"], "Content-Type": "application/json"})
        with OPENER.open(req, timeout=10) as r:
            return json.load(r)

    def _poll(self):
        weather_at = 0.0
        while True:
            try:
                states = self._call("/api/states")
                with self.lock:
                    self.states = states
                if self.weather_on and time.time() - weather_at > 900:
                    weather_at = time.time()
                    self._weather()
            except (OSError, ValueError, KeyError) as e:
                print("house:", type(e).__name__, e, flush=True)
            self.woken.wait(10)
            self.woken.clear()

    def _weather(self):
        where = self._call("/api/config")
        url = ("https://api.open-meteo.com/v1/forecast?current=temperature_2m,weather_code&latitude=%.1f&longitude=%.1f"
               % (where["latitude"], where["longitude"]))
        with OPENER.open(url, timeout=10) as r:
            now = json.load(r)["current"]
        self.sky = (round(now["temperature_2m"]), int(now["weather_code"]))

    def weather(self, lang):
        if not self.sky:
            return ""
        degrees, code = self.sky
        return f"{degrees}°C  {SKY.get(code, ('', ''))[lang == 'fr']}".strip()

    def picked(self):
        with self.lock:
            by = {s["entity_id"].lower(): s for s in self.states}
            names = {str(s["attributes"].get("friendly_name", "")).lower(): s for s in self.states}
            states = list(self.states)
        try:
            wanted = [str(w).lower() for w in json.loads(self.wanted.read_text(encoding="utf-8"))]
            return [by.get(w) or names[w] for w in wanted if w in by or w in names][:6]
        except (OSError, ValueError, TypeError):
            pass
        ok = [s for s in states if s["state"] not in ("unavailable", "unknown")]
        name = lambda s: str(s["attributes"].get("friendly_name", s["entity_id"]))
        toggles = sorted((s for s in ok if s["entity_id"].split(".")[0] in TOGGLES[:2]),
                         key=lambda s: (s["entity_id"][0] != "l", name(s)))[:4]
        heat = [s for s in ok if s["attributes"].get("device_class") == "temperature" and s["entity_id"].startswith("sensor.")]
        return (toggles + sorted(heat, key=name))[:6]

    def tiles(self, fit):
        """[(kind, name, state)] for the board; fit makes a text something its font can draw."""
        out = []
        for s in self.picked():
            domain = s["entity_id"].split(".")[0]
            kind = "t" if domain in TOGGLES else "b" if domain in PRESSES else "s"
            unit = s["attributes"].get("unit_of_measurement", "")
            state = s["state"] if kind == "t" else "" if kind == "b" else (s["state"] + unit)
            out.append((kind, fit(s["attributes"].get("friendly_name", s["entity_id"]), 22), fit(state, 14)))
        return out

    # ---- the choice of tiles, kept in tiles.json as entity ids
    @staticmethod
    def _plain(text):
        import unicodedata
        text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
        return [w for w in re.findall(r"[a-z0-9]+", text) if w not in ("the", "le", "la", "les", "l", "de", "du", "des", "d", "my", "mon", "ma")]

    def find(self, query, among=None):
        """The entities whose name holds every word of the query; one whose name is exactly it wins."""
        wanted = self._plain(query)
        with self.lock:
            pool = among if among is not None else [s for s in self.states if s["entity_id"].split(".")[0] in TOGGLES + PRESSES + ("sensor",)
                                                    and s["state"] not in ("unavailable",)]
        found = [s for s in pool if wanted and all(w in self._plain(s["attributes"].get("friendly_name", s["entity_id"])) for w in wanted)]
        exact = [s for s in found if self._plain(s["attributes"].get("friendly_name", "")) == wanted]
        return exact or found

    def edit(self, add, query):
        """("done", name) | ("none" | "many" | "full" | "already" | "absent", names): add to or take off the board's tiles."""
        shown = self.picked()
        if add:
            found = [s for s in self.find(query) if s["entity_id"] not in [x["entity_id"] for x in shown]] or self.find(query)
            if not found:
                return "none", []
            if len(found) > 1:
                return "many", [str(s["attributes"].get("friendly_name", s["entity_id"])) for s in found[:3]]
            if found[0]["entity_id"] in [x["entity_id"] for x in shown]:
                return "already", [found[0]["attributes"].get("friendly_name", "")]
            if len(shown) >= 6:
                return "full", []
            ids = [x["entity_id"] for x in shown] + [found[0]["entity_id"]]
        else:
            found = self.find(query, among=shown)
            if not found:
                return "absent", []
            if len(found) > 1:
                return "many", [str(s["attributes"].get("friendly_name", s["entity_id"])) for s in found[:3]]
            ids = [x["entity_id"] for x in shown if x is not found[0]]
        self.wanted.write_text(json.dumps(ids, indent=1), encoding="utf-8")
        return "done", [str(found[0]["attributes"].get("friendly_name", found[0]["entity_id"]))]

    def catalog(self):
        """Everything that can be a tile, lights first: the states the Choose screen lists (at most 60)."""
        order = {"light": 0, "switch": 1, "input_boolean": 1, "fan": 1, "scene": 2, "script": 2, "button": 2, "sensor": 3}
        with self.lock:
            states = [s for s in self.states if s["state"] != "unavailable" and s["entity_id"].split(".")[0] in order
                      and (not s["entity_id"].startswith("sensor.") or s["attributes"].get("device_class") in
                           ("temperature", "humidity", "power", "energy", "battery", "co2", "pressure"))]
        name = lambda s: str(s["attributes"].get("friendly_name", s["entity_id"])).lower()
        return sorted(states, key=lambda s: (order[s["entity_id"].split(".")[0]], name(s)))[:60]

    def pick(self, i, listed):
        """Tap on row i of the Choose screen: it joins the tiles, or leaves them. Returns False when six are there already."""
        if i >= len(listed):
            return True
        shown = [s["entity_id"] for s in self.picked()]
        entity = listed[i]["entity_id"]
        if entity in shown:
            shown.remove(entity)
        elif len(shown) >= 6:
            return False
        else:
            shown.append(entity)
        self.wanted.write_text(json.dumps(shown, indent=1), encoding="utf-8")
        return True

    def press(self, i):
        picked = self.picked()
        if i >= len(picked):
            return
        entity = picked[i]["entity_id"]
        domain = entity.split(".")[0]
        if domain in TOGGLES:
            self._call("/api/services/homeassistant/toggle", {"entity_id": entity})
        elif domain in PRESSES:
            self._call("/api/services/%s/%s" % (domain, "press" if domain == "button" else "turn_on"), {"entity_id": entity})
        else:
            return
        time.sleep(0.4)
        self.woken.set()
