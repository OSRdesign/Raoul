"""Price histories for a whiteboard chart: a crypto-currency from CoinGecko, a stock or an index from Stooq. The brain
asks with a chart block's `quote` {kind, symbol, range, currency}; it never gives a link, a host or a path.

Guards (docs/WHITEBOARD.md, "Market charts"):
- the hosts are fixed here (HOSTS): api.coingecko.com and stooq.com, nothing else is ever asked
- the symbol must match SYMBOL (ASCII letters, digits, . - and a leading ^, at most 12) and is only ever %-encoded
  into the query string; the one path part that varies, CoinGecko's coin id, comes from CoinGecko's own answer (or
  the table below) and must match COIN_ID
- the transport is webimage's: every address public, the connection pinned to it, TLS verified against the name,
  a fixed User-Agent, no cookies, no proxy; a redirect only to the same host; one deadline (webimage.DEADLINE,
  shared with a card's pictures), a body of at most MAX_BYTES

    s = series("crypto", "BTC", "3m", "usd")      # {"symbol", "name", "currency", "points": [(datetime, value)]...}
    line(s)        # 'chart BTC 3m: 61,200 -> 67,900 (+11.0%), low 58,400, high 70,100, currency USD'
    im, caption = picture(s, "line")
"""
import csv, datetime, http.client, io, json, math, re, threading, time, urllib.parse

import webimage as WI

HOSTS = {"crypto": "api.coingecko.com", "stock": "stooq.com"}  # the only hosts this module ever asks
RANGES = {"1w": 7, "1m": 30, "3m": 90, "6m": 180, "1y": 365}  # range -> calendar days
ALIASES = {"7d": "1w", "1wk": "1w", "week": "1w", "30d": "1m", "1mo": "1m", "month": "1m", "90d": "3m",
           "3mo": "3m", "180d": "6m", "6mo": "6m", "12m": "1y", "365d": "1y", "1yr": "1y", "year": "1y"}
DEFAULT_RANGE = "1m"
CURRENCIES = ("usd", "eur")
SYMBOL = re.compile(r"\^?[A-Za-z0-9][A-Za-z0-9.\-]*")  # and at most 12 characters, no ".."
MAX_SYMBOL = 12
COIN_ID = re.compile(r"[a-z0-9][a-z0-9\-]{0,79}")
MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 2
DEADLINE = WI.DEADLINE
CACHE_SECONDS = 300      # the same quote again within this is not asked again (the free services count calls)
LINE_POINTS = 40
BAR_POINTS = 12
USER_AGENT = WI.USER_AGENT
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# the reasons a chart is not shown, in plain words (the brain reads them)
NO_DATA = "no price data for that symbol"
NO_ANSWER = "the price service did not answer"
TIMED_OUT = "the price service did not answer in time"
BUSY = "the price service is busy (rate limited); try again in a minute"
BAD_SYMBOL = "the symbol must be letters, digits, . - or a leading ^, at most 12 characters"
BAD_KIND = 'quote kind must be "crypto" or "stock"'
REFUSED = "the price service refused the request"  # a web page instead of data (a browser check, a key wanted)

# well-known coins, so that they cost no search call: ticker or name -> (CoinGecko id, ticker, name)
COINS = {k: v for v in (("bitcoin", "BTC", "Bitcoin"), ("ethereum", "ETH", "Ethereum"), ("solana", "SOL", "Solana"),
                        ("ripple", "XRP", "XRP"), ("dogecoin", "DOGE", "Dogecoin"), ("cardano", "ADA", "Cardano"),
                        ("litecoin", "LTC", "Litecoin"), ("binancecoin", "BNB", "BNB"), ("tether", "USDT", "Tether"),
                        ("polkadot", "DOT", "Polkadot"), ("tron", "TRX", "TRON"), ("chainlink", "LINK", "Chainlink"))
         for k in (v[0], v[1].lower(), v[2].lower())}
# Yahoo-style exchange suffixes -> (Stooq suffix, "" for none; currency of the prices)
SUFFIXES = {"US": ("us", "USD"), "L": ("uk", "GBX"), "LON": ("uk", "GBX"), "UK": ("uk", "GBX"),
            "DE": ("de", "EUR"), "F": ("de", "EUR"), "XETRA": ("de", "EUR"), "PA": ("fr", "EUR"), "FR": ("fr", "EUR"),
            "T": ("jp", "JPY"), "JP": ("jp", "JPY"), "HK": ("hk", "HKD"), "HU": ("hu", "HUF"), "BD": ("hu", "HUF"),
            "WA": ("", "PLN"), "PL": ("", "PLN")}
INDICES = {"^GSPC": "^spx", "^SPX": "^spx", "^IXIC": "^ndq", "^NDQ": "^ndq", "^NDX": "^ndx", "^DJI": "^dji",
           "^FCHI": "^cac", "^CAC": "^cac", "^GDAXI": "^dax", "^DAX": "^dax", "^FTSE": "^ukx", "^UKX": "^ukx",
           "^N225": "^nkx", "^NKX": "^nkx", "^HSI": "^hsi"}

_lock = threading.Lock()
_ids = {}        # what the brain called a coin -> (id, ticker, name), learnt from CoinGecko's search
_cache = {}      # (kind, symbol, range, currency) -> (when, series)


class Refused(WI.Refused):
    """A price history that is not shown; str() is the reason in plain words."""


def check(quote):
    """(the quote made plain: {kind, symbol, range, currency}, notes about what was mended), else Refused."""
    if not isinstance(quote, dict):
        raise Refused('quote must be an object such as {"kind": "crypto", "symbol": "BTC", "range": "3m"}')
    kind = quote.get("kind")
    kind = kind.strip().lower() if isinstance(kind, str) else kind
    if kind not in HOSTS:
        raise Refused(BAD_KIND)
    symbol = quote.get("symbol")
    symbol = symbol.strip() if isinstance(symbol, str) else None
    if not symbol or len(symbol) > MAX_SYMBOL or not SYMBOL.fullmatch(symbol) or ".." in symbol \
            or symbol.endswith(".") or (kind == "crypto" and "^" in symbol):
        raise Refused(BAD_SYMBOL)
    notes = []
    rng = quote.get("range")
    rng = rng.strip().lower() if isinstance(rng, str) else rng
    rng = ALIASES.get(rng, rng)
    if rng not in RANGES:
        if rng not in (None, ""):
            notes.append(f"range {str(rng)[:12]!r} is not one of {' '.join(RANGES)}, {DEFAULT_RANGE} used")
        rng = DEFAULT_RANGE
    cur = quote.get("currency")
    cur = cur.strip().lower() if isinstance(cur, str) else cur
    if cur not in CURRENCIES:
        if cur not in (None, ""):
            notes.append(f"currency {str(cur)[:8]!r} is not usd or eur, usd used")
        cur = "usd"
    return {"kind": kind, "symbol": symbol, "range": rng, "currency": cur}, notes


# ---- the guarded GET
def _ask(ips, host, target, headers, transport, deadline):
    """The answer of the first vetted address that answers (as webimage._ask, with these headers)."""
    for ip in ips[:2]:
        if time.monotonic() >= deadline:
            raise Refused(TIMED_OUT)
        try:
            return transport(ip, host, target, dict(headers), deadline)
        except (TimeoutError, OSError, http.client.HTTPException, ValueError) as e:
            if isinstance(e, TimeoutError) or time.monotonic() >= deadline:
                raise Refused(TIMED_OUT)
    raise Refused(NO_ANSWER)


def get(kind, target, accept, resolver=WI.resolve, transport=WI.https, deadline=None):
    """The body of https://HOSTS[kind]{target}, under webimage's guards, else Refused. target is built here from
    fixed parts and %-encoded values only."""
    host = HOSTS[kind]
    deadline = deadline or time.monotonic() + DEADLINE
    try:
        ips = WI.vet(host, resolver)
    except WI.Refused:
        raise Refused(NO_ANSWER)
    headers = {"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "identity", "Connection": "close"}
    for hop in range(MAX_REDIRECTS + 1):
        resp = _ask(ips, host, target, headers, transport, deadline)
        try:
            if resp.status in WI.REDIRECT:  # only to the same host, checked as any link
                where = (resp.getheader("Location") or "").strip()
                try:
                    to_host, target, _ = WI.check_url(urllib.parse.urljoin(f"https://{host}{target}", where))
                except WI.Refused:
                    raise Refused(NO_ANSWER)
                if not where or to_host != host:
                    raise Refused(NO_ANSWER)
                continue
            if resp.status == 429:
                raise Refused(BUSY)
            if resp.status == 404:
                raise Refused(NO_DATA)
            if resp.status != 200:
                raise Refused(f"the price service answered {int(resp.status)}")
            length = (resp.getheader("Content-Length") or "").strip()
            if length.isdigit() and int(length) > MAX_BYTES:
                raise Refused(NO_ANSWER)
            body = bytearray()
            while True:
                if time.monotonic() >= deadline:
                    raise Refused(TIMED_OUT)
                piece = resp.read1(65536)
                if not piece:
                    return bytes(body)
                body += piece
                if len(body) > MAX_BYTES:
                    raise Refused(NO_ANSWER)
        except Refused:
            raise
        except (TimeoutError, OSError, http.client.HTTPException, ValueError):
            raise Refused(TIMED_OUT if time.monotonic() >= deadline else NO_ANSWER)
        finally:
            try:
                resp.close()
            except Exception:
                pass
    raise Refused(NO_ANSWER)


# ---- CoinGecko
def _json(body):
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        raise Refused(NO_ANSWER)


def pick_coin(data, wanted):
    """(id, ticker, name) of the coin a search answer offers for `wanted` (a ticker or a name), else None: an exact
    ticker first (the largest market cap among equal tickers), then an exact id or name."""
    coins = data.get("coins") if isinstance(data, dict) else None
    if not isinstance(coins, list):
        return None
    w = wanted.lower()
    ok = [c for c in coins if isinstance(c, dict) and isinstance(c.get("id"), str) and COIN_ID.fullmatch(c["id"])]
    rank = lambda c: c["market_cap_rank"] if isinstance(c.get("market_cap_rank"), int) else 10 ** 9
    for match in (lambda c: str(c.get("symbol", "")).lower() == w,
                  lambda c: c["id"] == w or str(c.get("name", "")).lower() == w):
        found = sorted((c for c in ok if match(c)), key=rank)
        if found:
            c = found[0]
            return c["id"], str(c.get("symbol") or wanted).upper()[:MAX_SYMBOL], str(c.get("name") or c["id"])[:40]
    return None


def parse_chart(data):
    """[(UTC datetime, price)] of a market_chart answer, in time order; bad entries skipped."""
    prices = data.get("prices") if isinstance(data, dict) else None
    out = []
    for p in prices if isinstance(prices, list) else []:
        if isinstance(p, (list, tuple)) and len(p) >= 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                                for x in p[:2]):
            ms, v = p[0], float(p[1])
            if math.isfinite(v) and v > 0 and 0 < ms < 4e12:
                out.append((datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).replace(tzinfo=None), v))
    return sorted(out)


def coin(wanted, **net):
    """(id, ticker, name) for a ticker or a name: the table, what was learnt, else CoinGecko's search."""
    w = wanted.lower()
    with _lock:
        known = COINS.get(w) or _ids.get(w)
    if known:
        return known
    data = _json(get("crypto", "/api/v3/search?" + urllib.parse.urlencode({"query": w}), "application/json", **net))
    found = pick_coin(data, w)
    if not found:
        raise Refused(NO_DATA)
    with _lock:
        if len(_ids) > 500:
            _ids.clear()
        _ids[w] = found
    return found


def crypto(symbol, rng, currency, **net):
    cid, ticker, name = coin(symbol, **net)
    target = f"/api/v3/coins/{urllib.parse.quote(cid, safe='')}/market_chart?" + urllib.parse.urlencode(
        {"vs_currency": currency, "days": RANGES[rng]})
    points = parse_chart(_json(get("crypto", target, "application/json", **net)))
    if len(points) < 2:
        raise Refused(NO_DATA)
    return {"kind": "crypto", "symbol": ticker, "name": name, "range": rng, "currency": currency.upper(),
            "points": points}


# ---- Stooq
def stooq_symbol(symbol):
    """(Stooq's symbol, the currency of its prices or "" for an index, the symbol to show)."""
    s = symbol.upper()
    if s.startswith("^"):
        return INDICES.get(s, s.lower()), "", s
    base, dot, suffix = s.rpartition(".")
    if not dot:
        return s.lower() + ".us", "USD", s
    if suffix in SUFFIXES:
        code, cur = SUFFIXES[suffix]
        return base.lower() + ("." + code if code else ""), cur, s
    if len(suffix) == 1:  # a US share class: BRK.B is brk-b.us
        return f"{base.lower()}-{suffix.lower()}.us", "USD", s
    return s.lower(), "", s


def parse_csv(body):
    """[(datetime, close)] of a Stooq daily CSV, in date order; None when the answer is not such a CSV at all."""
    text = body.decode("utf-8", "replace").strip().lstrip("\ufeff")
    if not text or text.lower().startswith("no data"):
        return []
    rows = list(csv.reader(io.StringIO(text)))
    head = [h.strip().lower() for h in rows[0]] if rows else []
    if "date" not in head or "close" not in head:
        return None
    di, ci = head.index("date"), head.index("close")
    out = []
    for r in rows[1:]:
        try:
            d = datetime.datetime.strptime(r[di].strip(), "%Y-%m-%d")
            v = float(r[ci])
        except (IndexError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            out.append((d, v))
    return sorted(out)


def stock(symbol, rng, currency, today=None, **net):
    sym, cur, shown = stooq_symbol(symbol)
    days = RANGES[rng]
    today = today or datetime.date.today()
    query = urllib.parse.urlencode({"s": sym, "d1": (today - datetime.timedelta(days=days + 10)).strftime("%Y%m%d"),
                                    "d2": today.strftime("%Y%m%d"), "i": "d"})
    body = get("stock", "/q/d/l/?" + query, "text/csv", **net)
    points = parse_csv(body)
    if points is None:
        if b"limit" in body.lower():  # "Exceeded the daily hits limit"
            raise Refused(BUSY)
        raise Refused(REFUSED if b"<html" in body[:2000].lower() else NO_ANSWER)
    if points:
        start = points[-1][0] - datetime.timedelta(days=days)
        points = [p for p in points if p[0] >= start]
    if len(points) < 2:
        raise Refused(NO_DATA)
    return {"kind": "stock", "symbol": shown, "name": shown, "range": rng, "currency": cur or "points",
            "points": points}


def series(kind, symbol, range=DEFAULT_RANGE, currency="usd", resolver=WI.resolve, transport=WI.https,
           deadline=None, today=None):
    """The price history a quote asks for: {kind, symbol, name, range, currency, points: [(datetime, value)]},
    every guard of the module's doc applied, else Refused with the reason in plain words."""
    q, _ = check({"kind": kind, "symbol": symbol, "range": range, "currency": currency})
    key = (q["kind"], q["symbol"].lower(), q["range"], q["currency"])
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    net = {"resolver": resolver, "transport": transport, "deadline": deadline or time.monotonic() + DEADLINE}
    if q["kind"] == "crypto":
        s = crypto(q["symbol"], q["range"], q["currency"], **net)
    else:
        s = stock(q["symbol"], q["range"], q["currency"], today=today, **net)
    with _lock:
        if len(_cache) > 100:
            _cache.clear()
        _cache[key] = (time.monotonic(), s)
    return s


def fetch_all(quotes, timeout=DEADLINE, resolver=WI.resolve, transport=WI.https, log=print):
    """[(series, None) or (None, reason)] for each quote (checked dicts), all fetched side by side within one
    deadline; what is not done by then is TIMED_OUT. Never raises."""
    deadline = time.monotonic() + timeout
    results, lock, closed = [None] * len(quotes), threading.Lock(), [False]

    def one(i, q):
        try:
            got = (series(q["kind"], q["symbol"], q["range"], q["currency"], resolver, transport, deadline), None)
        except WI.Refused as e:
            got = (None, str(e))
        except Exception:  # never a reason to fail the card
            got = (None, NO_ANSWER)
        with lock:
            if not closed[0]:
                results[i] = got
    threads = [threading.Thread(target=one, args=(i, q), daemon=True) for i, q in enumerate(quotes)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, deadline + 0.5 - time.monotonic()))
    with lock:
        closed[0] = True
        out = [r or (None, TIMED_OUT) for r in results]
    for q, (s, why) in zip(quotes, out):
        log(f"board chart {q.get('kind')} {q.get('symbol')} {q.get('range')}: "
            f"{len(s['points']) if s else why} {time.strftime('%H:%M:%S')}", flush=True)
    return out


# ---- what is drawn and said
def downsample(points, n):
    """At most n of the points, evenly spread, the first and the last kept, and the lowest and the highest too (each
    takes the place of the nearest pick)."""
    m = len(points)
    if m <= n:
        return list(points)
    if n < 2:
        return [points[-1]]
    picks = sorted({round(k * (m - 1) / (n - 1)) for k in range(n)})
    values = [p[1] for p in points]
    for j in (values.index(min(values)), values.index(max(values))):
        if j not in picks:
            inner = [k for k in range(1, len(picks) - 1)]
            if inner:
                near = min(inner, key=lambda k: abs(picks[k] - j))
                picks[near] = j
                picks.sort()
    return [points[k] for k in sorted(set(picks))]


def summary(s):
    """{first, last, low, high, change (percent)} of a series."""
    v = [p[1] for p in s["points"]]
    return {"first": v[0], "last": v[-1], "low": min(v), "high": max(v), "change": (v[-1] / v[0] - 1) * 100}


def amount(v):
    """A price to say: 61,234 / 227.52 / 0.08123."""
    a = abs(v)
    if a >= 1000:
        return f"{v:,.0f}"
    if a >= 1:
        return f"{v:,.2f}"
    return f"{v:.{max(2, 3 - math.floor(math.log10(a)))}f}" if a else "0"


def percent(change):
    return f"{change:+.1f}%" if abs(change) < 1000 else f"{change:+,.0f}%"


def line(s):
    """What the brain is told about a chart it asked for: the figures to speak."""
    m = summary(s)
    return (f"chart {s['symbol']} {s['range']}: {amount(m['first'])} -> {amount(m['last'])} ({percent(m['change'])}), "
            f"low {amount(m['low'])}, high {amount(m['high'])}, currency {s['currency']}")


def day(d, span_days):
    """A date under the chart: Sep 3, or Sep '25 over half a year or more."""
    return f"{MONTHS[d.month - 1]} '{d.year % 100:02d}" if span_days > 200 else f"{MONTHS[d.month - 1]} {d.day}"


def picture(s, kind="line", title=""):
    """(the chart of a series as a 300x120 PIL image, its caption). line: up to LINE_POINTS points, 4 dates under
    it, low, high and last written on it, the symbol and the change on top; bar: up to BAR_POINTS bars."""
    import charts
    m = summary(s)
    span = (s["points"][-1][0] - s["points"][0][0]).days
    caption = title.strip() if isinstance(title, str) and title.strip() else f"{s['name']}, {s['range']}"
    unit = "" if s["currency"] == "points" else s["currency"]
    if kind == "bar":
        pts = downsample(s["points"], BAR_POINTS)
        im = charts.render("bar", [day(d, span) for d, _ in pts], [v for _, v in pts], unit=unit)
        return im, f"{caption} ({percent(m['change'])})"
    pts = downsample(s["points"], LINE_POINTS)
    n = len(pts)
    at = sorted({round(k * (n - 1) / 3) for k in range(4)}) if n >= 4 else list(range(n))
    head = f"{s['symbol']}  {s['range']}" + (f"  {unit}" if unit else "")
    im = charts.render_dense([v for _, v in pts], [(i, day(pts[i][0], span)) for i in at], head, m["change"])
    return im, caption
