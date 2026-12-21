"""The weather on a touch board: the clock's line, and a forecast screen of the next 8 hours and 5 days.

Off unless raoul.env has RAOUL_WEATHER=1. Then, for the weather only:
  * the server's position is looked up from its internet address (ipwho.is), unless you said a city: weather.json
  * open-meteo.com gets a position rounded to about 10 km, and the names of cities you ask about (its city search)
Nothing else leaves the house.
"""
import json, os, pathlib, re, threading, time, urllib.parse, urllib.request
from io import BytesIO

HERE = pathlib.Path(__file__).parent
SAVED = HERE / "weather.json"
SKY = {  # WMO weather code: (picture, English, French)
    0: ("sun", "Clear", "Dégagé"), 1: ("sun", "Mostly clear", "Peu nuageux"), 2: ("part", "Partly cloudy", "Éclaircies"),
    3: ("cloud", "Cloudy", "Couvert"), 45: ("fog", "Fog", "Brouillard"), 48: ("fog", "Fog", "Brouillard"),
    51: ("rain", "Drizzle", "Bruine"), 53: ("rain", "Drizzle", "Bruine"), 55: ("rain", "Drizzle", "Bruine"),
    56: ("rain", "Freezing drizzle", "Bruine verglaçante"), 57: ("rain", "Freezing drizzle", "Bruine verglaçante"),
    61: ("rain", "Rain", "Pluie"), 63: ("rain", "Rain", "Pluie"), 65: ("rain", "Heavy rain", "Forte pluie"),
    66: ("rain", "Freezing rain", "Pluie verglaçante"), 67: ("rain", "Freezing rain", "Pluie verglaçante"),
    71: ("snow", "Snow", "Neige"), 73: ("snow", "Snow", "Neige"), 75: ("snow", "Heavy snow", "Forte neige"),
    77: ("snow", "Snow grains", "Grésil"), 80: ("rain", "Showers", "Averses"), 81: ("rain", "Showers", "Averses"),
    82: ("rain", "Heavy showers", "Fortes averses"), 85: ("snow", "Snow showers", "Averses de neige"),
    86: ("snow", "Snow showers", "Averses de neige"), 95: ("storm", "Storm", "Orage"), 96: ("storm", "Storm", "Orage"),
    99: ("storm", "Storm", "Orage"),
}
DAYS = {"en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), "fr": ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")}
ICONS = ("sun", "part", "cloud", "fog", "rain", "snow", "storm", "moon", "moonpart")
SIZE = 36


def get(url, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "raoul"}), timeout=timeout) as r:
        return json.load(r)


def sky(code, lang, day=True):
    kind, en, fr = SKY.get(int(code), ("cloud", "", ""))
    if not day and kind in ("sun", "part"):
        kind = "moon" if kind == "sun" else "moonpart"
    return kind, (fr if lang == "fr" else en)


# ---- the pictures: drawn here, kept on the board's SD card as 16-bit colour with an alpha byte
def icon_file(kind):
    from PIL import Image, ImageDraw
    big = 4 * SIZE
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sun_c, cloud_c, dark_c, rain_c = (255, 200, 60, 255), (200, 207, 222, 255), (140, 150, 172, 255), (90, 170, 255, 255)
    u = big / 36

    def disc(x, y, r, c):
        d.ellipse([(x - r) * u, (y - r) * u, (x + r) * u, (y + r) * u], fill=c)

    def sun(x, y, r):
        import math
        for k in range(8):
            a = k * math.pi / 4
            d.line([(x + math.cos(a) * (r + 2)) * u, (y + math.sin(a) * (r + 2)) * u, (x + math.cos(a) * (r + 5)) * u, (y + math.sin(a) * (r + 5)) * u], fill=sun_c, width=int(1.6 * u))
        disc(x, y, r, sun_c)

    def cloud(x, y, r, c=cloud_c):
        disc(x - r * 0.6, y + r * 0.2, r * 0.55, c)
        disc(x + r * 0.2, y - r * 0.15, r * 0.7, c)
        disc(x + r * 0.75, y + r * 0.2, r * 0.5, c)
        d.rectangle([(x - r * 0.6) * u, (y + r * 0.2) * u, (x + r * 0.75) * u, (y + r * 0.7) * u], fill=c)

    if kind == "sun":
        sun(18, 18, 7)
    elif kind == "part":
        sun(13, 12, 5)
        cloud(20, 22, 12)
    elif kind == "cloud":
        cloud(18, 19, 14)
    elif kind == "fog":
        cloud(18, 14, 11)
        for k in range(3):
            d.line([6 * u, (26 + k * 4) * u, 30 * u, (26 + k * 4) * u], fill=cloud_c, width=int(1.8 * u))
    elif kind == "rain":
        cloud(18, 13, 11, dark_c)
        for k in (-1, 0, 1):
            d.line([(18 + k * 6) * u, 26 * u, (16 + k * 6) * u, 32 * u], fill=rain_c, width=int(2 * u))
    elif kind == "snow":
        cloud(18, 13, 11)
        for k in (-1, 0, 1):
            disc(18 + k * 6, 29, 1.6, (240, 243, 250, 255))
    elif kind == "storm":
        cloud(18, 12, 11, (110, 118, 140, 255))
        d.polygon([(19 * u, 21 * u), (13 * u, 30 * u), (18 * u, 29 * u), (15 * u, 35 * u), (24 * u, 25 * u), (19 * u, 26 * u)], fill=sun_c)
    elif kind in ("moon", "moonpart"):
        moon_layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        md = ImageDraw.Draw(moon_layer)
        cx, cy, r = (18, 18, 8) if kind == "moon" else (13, 12, 6)
        md.ellipse([(cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u], fill=(225, 228, 240, 255))
        md.ellipse([(cx + r * 0.45 - r * 0.85) * u, (cy - r * 0.3 - r * 0.85) * u, (cx + r * 0.45 + r * 0.85) * u, (cy - r * 0.3 + r * 0.85) * u], fill=(0, 0, 0, 0))
        # cut the bite out: erase where the second disc is
        mask = Image.new("L", im.size, 255)
        ImageDraw.Draw(mask).ellipse([(cx + r * 0.45 - r * 0.85) * u, (cy - r * 0.3 - r * 0.85) * u, (cx + r * 0.45 + r * 0.85) * u, (cy - r * 0.3 + r * 0.85) * u], fill=0)
        moon_layer.putalpha(Image.composite(moon_layer.getchannel("A"), Image.new("L", im.size, 0), mask))
        im.alpha_composite(moon_layer)
        if kind == "moonpart":
            cloud(20, 22, 12)
    small = im.resize((SIZE, SIZE), Image.LANCZOS)
    out = bytearray(SIZE.to_bytes(2, "little") * 2)
    for r, g, b, a in small.getdata():
        c = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
        out += bytes((c >> 8, c & 255, a))  # the other way round than usual: the board's colour order
    return bytes(out)


class Weather:
    def __init__(self, saved=SAVED):
        self.saved, self.lock = saved, threading.Lock()
        self.default, self.default_at = None, 0.0
        self.now = {}  # (lat, lon) -> (time, forecast)

    # ---- where
    def home(self):
        try:
            found = json.loads(self.saved.read_text(encoding="utf-8"))
            return found["name"], found.get("country", ""), float(found["lat"]), float(found["lon"])
        except (OSError, ValueError, KeyError):
            pass
        if not self.default or time.time() - self.default_at > 86400:
            where = get("https://ipwho.is/")
            if not where.get("success", True):
                raise OSError("no position from the internet address")
            self.default = (where["city"], where.get("country", ""), float(where["latitude"]), float(where["longitude"]))
            self.default_at = time.time()
        return self.default

    def find(self, city, lang):
        """(name, country, lat, lon) of the biggest place of that name, or None. A mis-heard end of the name is dropped."""
        words = city.split()
        for keep in range(len(words), 0, -1):
            found = get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=%s&language=%s"
                        % (urllib.parse.quote(" ".join(words[:keep])), lang))
            for r in found.get("results", [])[:1]:
                return r["name"], r.get("country", ""), r["latitude"], r["longitude"]

    def remember(self, place):
        self.saved.write_text(json.dumps({"name": place[0], "country": place[1], "lat": place[2], "lon": place[3]}), encoding="utf-8")

    # ---- what
    def forecast(self, place, fresh=False):
        key = (round(place[2], 1), round(place[3], 1))  # about 10 km: all that leaves the house
        if not fresh and key in self.now and time.time() - self.now[key][0] < 900:
            return self.now[key][1]
        url = ("https://api.open-meteo.com/v1/forecast?latitude=%.1f&longitude=%.1f&timezone=auto&forecast_days=6"
               "&current=temperature_2m,weather_code,is_day&hourly=temperature_2m,weather_code,is_day"
               "&daily=weather_code,temperature_2m_max,temperature_2m_min" % key)
        data = get(url)
        with self.lock:
            self.now[key] = (time.time(), data)
        return data

    @staticmethod
    def hours(data, count=8):
        """[(hour, degrees, code, is_day)] after the current hour."""
        h, here = data["hourly"], data["current"]["time"][:13]
        first = next((i for i, t in enumerate(h["time"]) if t[:13] > here), 0)
        return [(int(h["time"][i][11:13]), round(h["temperature_2m"][i]), h["weather_code"][i], h["is_day"][i])
                for i in range(first, min(first + count, len(h["time"])))]

    @staticmethod
    def days(data, count=5):
        d = data["daily"]
        out = []
        for i in range(min(count, len(d["time"]))):
            y, m, dd = map(int, d["time"][i].split("-"))
            out.append((time.strptime(d["time"][i], "%Y-%m-%d").tm_wday, round(d["temperature_2m_max"][i]),
                        round(d["temperature_2m_min"][i]), d["weather_code"][i]))
        return out

    def current(self, lang):
        """The clock's line: "7°C  Pluie"."""
        try:
            now = self.forecast(self.home())["current"]
        except (OSError, ValueError, KeyError):
            return ""
        return f"{round(now['temperature_2m'])}°C  {sky(now['weather_code'], lang, now['is_day'])[1]}".strip()

    def sentence(self, place, data, lang, abroad):
        now, today = data["current"], self.days(data, 1)[0]
        what = sky(now["weather_code"], lang, now["is_day"])[1].lower()
        name = f"{place[0]}, {place[1]}" if abroad and place[1] else place[0]
        degrees = round(now["temperature_2m"])
        if lang == "fr":
            return f"À {name}, il fait {degrees} degrés, {what}. Aujourd'hui, de {today[2]} à {today[1]} degrés."
        return f"In {name} it is {degrees} degrees, {what}. Today, {today[2]} to {today[1]} degrees."

    # ---- the screen (see firmware_core2/src/scene.h)
    def scene(self, place, data, lang, fit, seconds=20):
        fr = lang == "fr"
        card, dim, white = "181C24", "8C94A5", "EBEEF5"
        items = [{"k": "t", "x": 10, "y": 4, "w": 120, "f": 16, "c": white, "s": fit(place[0], 14)},
                 {"k": "t", "x": 110, "y": 6, "w": 200, "f": 14, "c": dim, "a": "r", "s": self.current_of(data, lang)},
                 {"k": "t", "x": 10, "y": 24, "f": 14, "c": dim, "s": "8 prochaines heures" if fr else "Next 8 hours"}]
        for i, (hour, degrees, code, day) in enumerate(self.hours(data)):
            x = 8 + i * 38
            label = f"{hour}h" if fr else f"{(hour % 12) or 12}{'am' if hour < 12 else 'pm'}"
            items += [{"k": "r", "x": x, "y": 40, "w": 36, "h": 82, "c": card, "r": 6},
                      {"k": "t", "x": x, "y": 44, "w": 36, "f": 14, "c": dim, "a": "c", "s": label},
                      {"k": "i", "x": x, "y": 62, "n": sky(code, lang, day)[0]},
                      {"k": "t", "x": x, "y": 100, "w": 36, "f": 14, "c": white, "a": "c", "s": f"{degrees}°"}]
        items.append({"k": "t", "x": 10, "y": 124, "f": 14, "c": dim, "s": "5 jours" if fr else "5 days"})
        for i, (wday, hi, lo, code) in enumerate(self.days(data)):
            x = 8 + i * 62
            name = ("Auj." if fr else "Today") if i == 0 else DAYS[lang if lang in DAYS else "en"][wday]
            items += [{"k": "r", "x": x, "y": 140, "w": 58, "h": 84, "c": card, "r": 6},
                      {"k": "t", "x": x, "y": 143, "w": 58, "f": 14, "c": white, "a": "c", "s": name},
                      {"k": "i", "x": x + 11, "y": 160, "n": sky(code, lang)[0]},
                      {"k": "t", "x": x, "y": 200, "w": 29, "f": 14, "c": white, "a": "c", "s": f"{hi}°"},
                      {"k": "t", "x": x + 29, "y": 200, "w": 29, "f": 14, "c": dim, "a": "c", "s": f"{lo}°"}]
        return json.dumps({"t": seconds, "bg": "07090D", "i": items}, ensure_ascii=False, separators=(",", ":")).encode()

    @staticmethod
    def current_of(data, lang):
        now = data["current"]
        return f"{round(now['temperature_2m'])}°C  {sky(now['weather_code'], lang, now['is_day'])[1]}"


# ---- what is said to ask for it
def _plain(text):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(text).replace("\u2019", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9']+", text))


SET = re.compile(r"(?:(?:set|change|move|update|put) (?:my )?(?:current )?(?:location|city|position|place)(?: to| as)?|"
                 r"my (?:location|city|position) is|i live in|"
                 r"(?:change|mets|met|definis|regle|passe|parametre|parametres|configure|configures|fixe|fixes)(?: ma| la| mon)? "
                 r"(?:ville|position|localisation|lieu)(?: a| en| au| pour| sur)?|"
                 r"ma (?:ville|position) est|j'habite (?:a|en|au)) (.+)")
REFRESH = re.compile(r"(?:(?:refresh|update|reload|renew) (?:the |my )?(?:weather|forecast)(?: forecast)?|"
                     r"(?:mets|met|mettre|remets|actualise|actualiser|rafraichis|rafraichir|recharge) (?:a jour )?(?:la |les )?(?:meteo|previsions?)|"
                     r"(?:mise )?a jour (?:de )?(?:la |les )?(?:meteo|previsions?))(?: (?:a|de|pour|en|au|sur|in|for) (.+))?")
SHOW = re.compile(r"(?:(?:what's|what is|how's|how is|show me|give me|tell me|show|check) )?(?:the )?(?:weather|forecast)"
                  r"(?: like| today| now| please)*(?: (?:in|for|at|of))? ?(.*)|"
                  r"(?:(?:quelle est|donne moi|montre moi|dis moi|affiche) )?(?:la )?(?:meteo|prevision|previsions)(?: (?:du jour|aujourd'hui))?(?: (?:a|de|pour|en|au|sur|d'))? ?(.*)|"
                  r"quel temps (?:fait il|va t il faire)(?: (?:a|en|au|sur))? ?(.*)")


def weather_command(text):
    """("set", city) to change the home city, ("show", city or "") for a forecast, or None."""
    t = re.sub(r"^(?:(?:please|s'il te plait|raoul|bob|hey|ok|peux tu|can you|could you|pour la meteo|for the weather|et) )+", "", _plain(text))
    t = re.sub(r"(?: (?:please|s'il te plait|aujourd'hui|today|now|maintenant|demain|tomorrow))+$", "", t)
    m = SET.fullmatch(t)
    if m:
        return "set", m.group(1).strip()
    m = REFRESH.fullmatch(t) or (REFRESH.fullmatch("mets " + t) if t.startswith("a jour") else None)  # "a jour la meteo" is what is left of "mets a jour la meteo"
    if m:
        return "refresh", (m.group(1) or "").strip()
    m = SHOW.fullmatch(t)
    if m:
        return "show", next((g for g in m.groups() if g), "").strip()
    return None
