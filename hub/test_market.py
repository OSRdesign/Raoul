"""Market charts (market.py): the quote's checks, the fixed hosts, CoinGecko's JSON and Stooq's CSV, failures in plain
words, downsampling and drawing. A fake resolver and a fake network: no test touches the internet. Quick on its own
(python test_market.py [folder for the PNGs]); test_logic.py runs it too."""
import datetime, json, pathlib, socket, sys, tempfile, time

import market as MK
import test_webimage as TW
import whiteboard as WB

PUBLIC = TW.PUBLIC
TODAY = datetime.date(2026, 12, 22)


class Net:
    """A fake internet for the two price services: answers made by a function of (host, path, query); every lookup
    and request recorded."""

    def __init__(self, answer, names=None):
        self.answer, self.lookups, self.calls = answer, [], []
        self.names = names or {"api.coingecko.com": [PUBLIC], "stooq.com": [PUBLIC]}

    def resolve(self, host):
        self.lookups.append(host)
        if host not in self.names:
            raise socket.gaierror("no such name")
        return self.names[host]

    def transport(self, ip, host, target, headers, deadline):
        self.calls.append((ip, host, target, dict(headers)))
        path, _, query = target.partition("?")
        got = self.answer(host, path, query)
        return got() if callable(got) else got

    def series(self, kind, symbol, rng="3m", currency="usd", deadline=None):
        return MK.series(kind, symbol, rng, currency, self.resolve, self.transport, deadline, today=TODAY)


def ok(body, ctype="application/json"):
    body = body if isinstance(body, bytes) else body.encode()
    return lambda: TW.Answer(200, {"Content-Type": ctype, "Content-Length": str(len(body))}, body)


def gecko_chart(days, start=60000.0, step=1.0005):
    """A market_chart answer: hourly prices for days, rising slowly, ending now."""
    end = int(datetime.datetime(2026, 12, 22, tzinfo=datetime.timezone.utc).timestamp() * 1000)
    n = days * 24
    prices = [[end - (n - 1 - i) * 3600_000, start * step ** i] for i in range(n)]
    return json.dumps({"prices": prices, "market_caps": prices, "total_volumes": prices})


def stooq_csv(days, start=200.0):
    rows = ["Date,Open,High,Low,Close,Volume"]
    for i in range(days, -1, -1):
        d = TODAY - datetime.timedelta(days=i)
        if d.weekday() < 5:
            v = start + (days - i) * 0.5
            rows.append(f"{d:%Y-%m-%d},{v},{v + 1},{v - 1},{v},1000")
    return "\n".join(rows) + "\n"


SEARCH = {"coins": [{"id": "pepe-fake", "name": "Pepe Fake", "symbol": "PEPE", "market_cap_rank": 900},
                    {"id": "pepe", "name": "Pepe", "symbol": "PEPE", "market_cap_rank": 30},
                    {"id": "../../admin", "name": "Evil", "symbol": "EVIL", "market_cap_rank": 1},
                    {"id": "kaspa", "name": "Kaspa", "symbol": "KAS", "market_cap_rank": None}]}


def services(chart=None, search=None, csv=None):
    """A fake CoinGecko and Stooq."""
    chart = chart or gecko_chart(90)

    def answer(host, path, query):
        if host == "api.coingecko.com" and path == "/api/v3/search":
            return ok(json.dumps(search or SEARCH))
        if host == "api.coingecko.com" and path.startswith("/api/v3/coins/") and path.endswith("/market_chart"):
            return ok(chart)
        if host == "stooq.com" and path == "/q/d/l/":
            return ok(csv if csv is not None else stooq_csv(400), "text/csv")
        return TW.Answer(404)
    return answer


def why(fn):
    try:
        fn()
        return "ok"
    except MK.Refused as e:
        return str(e)


def fresh():
    MK._cache.clear()
    MK._ids.clear()


def run(check, out=None):
    out = pathlib.Path(out or tempfile.mkdtemp())

    # ---- the quote
    q, notes = MK.check({"kind": " Crypto", "symbol": " BTC ", "range": "90d", "currency": "EUR"})
    check("market: a quote is made plain (kind, symbol, range alias, currency)",
          q == {"kind": "crypto", "symbol": "BTC", "range": "3m", "currency": "eur"} and notes == [])
    q, notes = MK.check({"kind": "stock", "symbol": "AIR.PA", "range": "2w", "currency": "gbp"})
    check("market: an unknown range or currency is mended and said",
          q["range"] == MK.DEFAULT_RANGE and q["currency"] == "usd" and len(notes) == 2)
    bad = ["BTC USD", "a/b", "../etc", "..", "?x=1", "BTC?x=", "btc#x", "btc&x=1", "\uff22\uff34\uff23", "bitco\u00efn",
           "A" * 13, "", "  ", None, 42, ["BTC"], "a..b", ".BTC", "BTC.", "x%2F", "@evil", "bt\nc", "b\u200bt",
           "evil.com/x", "http://x", "\\x", "^^SPX", "-x"]
    net = Net(services())
    got = {repr(s)[:24]: why(lambda s=s: MK.series("stock", s, "1m", "usd", net.resolve, net.transport))
           for s in bad}
    check("market: a symbol with spaces, slashes, ../, ?, #, &, %, unicode, control characters or more than 12 is "
          "refused, nothing looked up or fetched " + str({k: v for k, v in got.items() if v != MK.BAD_SYMBOL}),
          all(v == MK.BAD_SYMBOL for v in got.values()) and not net.lookups and not net.calls)
    check("market: a crypto symbol cannot be an index; a kind that is not crypto or stock is refused",
          why(lambda: MK.check({"kind": "crypto", "symbol": "^BTC"})) == MK.BAD_SYMBOL
          and why(lambda: MK.check({"kind": "web", "symbol": "BTC"})) == MK.BAD_KIND
          and why(lambda: MK.check({"kind": None, "symbol": "BTC"})) == MK.BAD_KIND
          and why(lambda: MK.check("BTC")) != "ok")

    # ---- only the two fixed hosts, the symbol only in the query string
    fresh()
    net = Net(services())
    for kind, sym in (("stock", "evil.com"), ("stock", "stooq.com.x"), ("crypto", "evil.com"), ("crypto", "PEPE"),
                      ("stock", "localhost"), ("crypto", "127.0.0.1"), ("stock", "AAPL"), ("crypto", "btc")):
        why(lambda: net.series(kind, sym))
    hosts = {c[1] for c in net.calls}
    paths = {c[2].partition("?")[0] for c in net.calls}
    check("market: whatever the symbol, only api.coingecko.com and stooq.com are asked, on fixed paths "
          + str(sorted(hosts | paths)),
          hosts <= set(MK.HOSTS.values()) and set(net.lookups) <= set(MK.HOSTS.values())
          and all(p in ("/api/v3/search", "/q/d/l/") or (p.startswith("/api/v3/coins/") and p.endswith("/market_chart"))
                  for p in paths)
          and not any("evil" in c[2].partition("?")[0] or "127" in c[2].partition("?")[0] for c in net.calls))
    check("market: the coin id in a path comes from CoinGecko's own answer, and one that is not an id is never used",
          ("api.coingecko.com", "/api/v3/coins/pepe/market_chart") in {(c[1], c[2].partition("?")[0]) for c in net.calls}
          and not any("admin" in c[2] for c in net.calls)
          and why(lambda: net.series("crypto", "EVIL")) == MK.NO_DATA)
    headers = net.calls[0][3] if net.calls else {}
    check("market: a fixed User-Agent, no cookies or credentials, identity encoding",
          headers.get("User-Agent") == "RaoulWhiteboard/1.0" and headers.get("Accept-Encoding") == "identity"
          and not {"Cookie", "Authorization", "Referer"} & set(headers))
    fresh()
    inside = Net(services(), {"api.coingecko.com": ["192.168.1.9"], "stooq.com": [PUBLIC, "10.0.0.1"]})
    check("market: a price service that resolves to a private address is not asked",
          why(lambda: inside.series("crypto", "btc")) == MK.NO_ANSWER
          and why(lambda: inside.series("stock", "AAPL")) == MK.NO_ANSWER and not inside.calls)
    redirect = {"n": 0}

    def moved(host, path, query):
        redirect["n"] += 1
        if path == "/q/d/l/" and redirect["n"] == 1:
            return TW.Answer(302, {"Location": "https://stooq.com/q/d/l/?s=aapl.us&i=d"})
        if path == "/q/d/l/":
            return TW.Answer(302, {"Location": "https://evil.example.org/q.csv"})
        return TW.Answer(404)
    fresh()
    net = Net(moved)
    check("market: a redirect to the same host is followed, one to another host refused",
          why(lambda: net.series("stock", "AAPL")) == MK.NO_ANSWER and len(net.calls) == 2
          and {c[1] for c in net.calls} == {"stooq.com"} and net.calls[1][2] == "/q/d/l/?s=aapl.us&i=d")

    # ---- CoinGecko
    fresh()
    net = Net(services(gecko_chart(90)))
    s = net.series("crypto", "BTC", "3m", "usd")
    q = net.calls[-1][2] if net.calls else ""
    check("market: a well-known coin needs no search; days and currency in the query",
          s["symbol"] == "BTC" and s["name"] == "Bitcoin" and s["currency"] == "USD" and len(s["points"]) == 2160
          and q == "/api/v3/coins/bitcoin/market_chart?vs_currency=usd&days=90" and len(net.calls) == 1)
    s2 = net.series("crypto", "btc", "3m", "usd")
    check("market: the same quote again within minutes is not asked again", s2 is s and len(net.calls) == 1)
    fresh()
    net = Net(services())
    s = net.series("crypto", "pepe", "1w", "eur")
    searched = [c[2] for c in net.calls if c[2].startswith("/api/v3/search")]
    check("market: another coin is searched (the largest of equal tickers), and remembered",
          s["symbol"] == "PEPE" and s["name"] == "Pepe" and searched == ["/api/v3/search?query=pepe"]
          and MK._ids.get("pepe") == ("pepe", "PEPE", "Pepe") and "vs_currency=eur&days=7" in net.calls[-1][2])
    check("market: a search: exact ticker first, then a name; nothing for an unknown one",
          MK.pick_coin(SEARCH, "kaspa") == ("kaspa", "KAS", "Kaspa") and MK.pick_coin(SEARCH, "kas")[0] == "kaspa"
          and MK.pick_coin(SEARCH, "nothing") is None and MK.pick_coin({"coins": "x"}, "a") is None
          and MK.pick_coin([], "a") is None)
    mixed = {"prices": [[1.7e12, 5.0], [1.7e12 + 1, None], ["x", 3], [1.7e12 + 2, float("nan")], [1.7e12 + 3, -1],
                        [True, 4], [1.7e12 + 4], [1.7e12 + 5, 6.5], "junk"]}
    check("market: CoinGecko's prices: bad entries skipped, in time order",
          [v for _, v in MK.parse_chart(mixed)] == [5.0, 6.5] and MK.parse_chart({}) == []
          and MK.parse_chart({"prices": None}) == [] and MK.parse_chart([]) == [])
    for body, reason in ((json.dumps({"prices": []}), MK.NO_DATA), ("<html>oops</html>", MK.NO_ANSWER),
                         (json.dumps({"prices": [[1.7e12, 3]]}), MK.NO_DATA)):
        fresh()
        net = Net(services(chart=body))
        check(f"market: a chart answer {body[:20]!r} is refused: {reason}", why(lambda: net.series("crypto", "eth")) == reason)

    # ---- Stooq
    check("market: Stooq symbols: US by default, exchange suffixes, share classes, indices",
          [MK.stooq_symbol(x)[:2] for x in ("AAPL", "air.pa", "BRK.B", "^GSPC", "VOD.L", "7203.T", "SAP.DE", "^XYZ")]
          == [("aapl.us", "USD"), ("air.fr", "EUR"), ("brk-b.us", "USD"), ("^spx", ""), ("vod.uk", "GBX"),
              ("7203.jp", "JPY"), ("sap.de", "EUR"), ("^xyz", "")])
    fresh()
    net = Net(services(csv=stooq_csv(400)))
    s = net.series("stock", "AAPL", "1m")
    q = net.calls[-1][2] if net.calls else ""
    days = (s["points"][-1][0] - s["points"][0][0]).days
    check("market: a stock's daily closes, the last 30 calendar days of the CSV, asked with dates",
          s["symbol"] == "AAPL" and s["currency"] == "USD" and days <= 30 and len(s["points"]) >= 20
          and s["points"][-1][1] == 400.0 and q.startswith("/q/d/l/?s=aapl.us&d1=2026") and q.endswith("&d2=20261222&i=d"))
    fresh()
    s = net.series("stock", "^GSPC", "1y")
    check("market: an index is asked as ^spx (encoded) and has points, not a currency",
          "s=%5Espx" in net.calls[-1][2] and s["currency"] == "points" and 360 <= (s["points"][-1][0] - s["points"][0][0]).days <= 365)
    gaps = "Date,Open,High,Low,Close,Volume\n2026-12-01,1,1,1,10,5\n2026-12-02,,,,,\nbad,row\n2026-12-03,1,1,1,12.5,5\n"
    check("market: Stooq's CSV: rows with missing values skipped, a BOM ignored, 'No data' and empty give nothing, "
          "anything else is not a CSV",
          [v for _, v in MK.parse_csv(("\ufeff" + gaps).encode())] == [10.0, 12.5] and MK.parse_csv(b"No data") == []
          and MK.parse_csv(b"") == [] and MK.parse_csv(b"<html>hello</html>") is None
          and MK.parse_csv(b"Date,Open\n2026-01-01,3\n") is None)
    for body, reason in (("No data", MK.NO_DATA), ("", MK.NO_DATA), ("Date,Open,High,Low,Close,Volume\n", MK.NO_DATA),
                         ("Exceeded the daily hits limit", MK.BUSY), ("<!DOCTYPE html><html><body>This site requires JavaScript to verify your browser</body></html>", MK.REFUSED),
                         ("garbage", MK.NO_ANSWER),
                         ("Date,Open,High,Low,Close,Volume\n2026-12-21,1,1,1,5,1\n", MK.NO_DATA)):
        fresh()
        net = Net(services(csv=body))
        check(f"market: a Stooq answer {body[:24]!r} is refused: {reason}", why(lambda: net.series("stock", "ZZZZ")) == reason)

    # ---- failures in plain words
    for status, reason in ((429, MK.BUSY), (404, MK.NO_DATA), (503, "the price service answered 503")):
        fresh()
        net = Net(lambda h, p, q, status=status: TW.Answer(status))
        check(f"market: an answer {status} says: {reason}", why(lambda: net.series("crypto", "btc")) == reason
              and why(lambda: net.series("stock", "AAPL")) == reason)

    def stuck(*a):
        raise TimeoutError
    fresh()
    net = Net(services())
    net.transport = lambda *a: stuck()
    nobody = Net(services(), {"elsewhere.example.org": [PUBLIC]})
    check("market: a service that times out, or a name that does not resolve, says so",
          why(lambda: net.series("crypto", "btc")) == MK.TIMED_OUT and why(lambda: nobody.series("stock", "AAPL")) == MK.NO_ANSWER)
    fresh()
    big = Net(lambda h, p, q: TW.Answer(200, {"Content-Type": "text/csv"}, b"x", endless=True))
    told = Net(lambda h, p, q: TW.Answer(200, {"Content-Length": str(MK.MAX_BYTES + 1)}, b""))
    check("market: a body beyond 1 MB is refused, read or announced",
          why(lambda: big.series("stock", "AAPL")) == MK.NO_ANSWER and why(lambda: told.series("stock", "AAPL")) == MK.NO_ANSWER)
    fresh()
    slow = Net(services())
    slow.transport = lambda *a: (time.sleep(2), TW.Answer(404))[1]
    began = time.monotonic()
    got = MK.fetch_all([{"kind": "crypto", "symbol": "btc", "range": "3m", "currency": "usd"},
                        {"kind": "stock", "symbol": "AAPL", "range": "1m", "currency": "usd"}],
                       timeout=0.4, resolver=slow.resolve, transport=slow.transport, log=lambda *a, **k: None)
    check("market: quotes fetched side by side, what is not done by the deadline timed out",
          [w for _, w in got] == [MK.TIMED_OUT, MK.TIMED_OUT] and time.monotonic() - began < 1.5)

    # ---- downsampling, summary, drawing
    pts = [(datetime.datetime(2026, 9, 1) + datetime.timedelta(days=i), 100 + (i % 17) * 3 - (40 if i == 53 else 0)
            + (60 if i == 71 else 0)) for i in range(90)]
    d40, d12 = MK.downsample(pts, 40), MK.downsample(pts, 12)
    check("market: downsampled to 40 or 12, first, last, lowest and highest kept, in order",
          len(d40) <= 40 and len(d12) <= 12 and d40[0] == pts[0] and d40[-1] == pts[-1] and d12[-1] == pts[-1]
          and pts[53] in d40 and pts[71] in d40 and pts[53] in d12 and pts[71] in d12
          and d40 == sorted(d40) and MK.downsample(pts[:5], 12) == pts[:5])
    s = {"kind": "crypto", "symbol": "BTC", "name": "Bitcoin", "range": "3m", "currency": "USD",
         "points": [(pts[0][0], 61200.0), (pts[1][0], 58400.0), (pts[2][0], 70100.0), (pts[3][0], 67900.0)]}
    check("market: what the brain is told: first -> last (change), low, high, currency",
          MK.line(s) == "chart BTC 3m: 61,200 -> 67,900 (+10.9%), low 58,400, high 70,100, currency USD"
          and MK.amount(227.5) == "227.50" and MK.amount(0.081234) == "0.08123")
    walk = [(datetime.datetime(2026, 9, 23) + datetime.timedelta(days=i), 61200 * (1 + 0.003 * i) + 2500 * ((i * 7) % 11 - 5) / 5)
            for i in range(90)]
    s = dict(s, points=walk)
    im, caption = MK.picture(s, "line")
    im.save(out / "market-line-90.png")
    bars, bcap = MK.picture(s, "bar", "Bitcoin")
    bars.save(out / "market-bar-90.png")
    flat, _ = MK.picture(dict(s, points=[(p[0], 5.0) for p in walk[:3]]), "line")
    check("market: a 90-point history drawn as a 300x120 line (and as bars), captioned; a flat one draws too",
          im.size == (300, 120) and bars.size == (300, 120) and flat.size == (300, 120) and caption == "Bitcoin, 3m"
          and bcap.startswith("Bitcoin (+") and len(set(im.getdata())) > 20)

    # ---- the whiteboard's chart block with a quote
    card = WB.Card.from_json({"title": "BTC", "blocks": [
        {"type": "title", "text": "Bitcoin"},
        {"type": "chart", "quote": {"kind": "crypto", "symbol": "BTC", "range": "3m"}, "title": "Bitcoin, 3 months"},
        {"type": "chart", "kind": "bar", "quote": {"kind": "stock", "symbol": "AAPL"}, "values": [1, 2]},
        {"type": "chart", "quote": {"kind": "stock", "symbol": "../../x"}}]})
    waiting = card.waiting()
    check("whiteboard: a chart with a quote is pending (a line unless bar), checked first; numbers beside it ignored",
          [(b["source"], b["kind"], b["quote"]["symbol"]) for b in waiting] == [("quote", "line", "BTC"), ("quote", "bar", "AAPL")]
          and waiting[1]["quote"]["range"] == MK.DEFAULT_RANGE
          and any("labels and values are left out" in n for n in card.notes)
          and f"block 4 (chart): chart not shown: {MK.BAD_SYMBOL}" in card.notes)
    fresh()
    net = Net(services())
    got = MK.fetch_all([b["quote"] for b in waiting], resolver=net.resolve, transport=net.transport, log=lambda *a, **k: None)
    for b, (s, reason) in zip(waiting, got):
        im = None
        if s:
            im, b["caption"] = MK.picture(s, b["kind"], b["caption"])
        card.resolve(b, im, reason)
    frame = card.encode()
    back = WB.Card.decode(frame)
    check("whiteboard: a fetched quote becomes a 300x120 image block with its caption",
          [(b["type"], b.get("w"), b.get("h"), b.get("caption")) for b in back.blocks]
          == [("title", None, None, None), ("image", 300, 120, "Bitcoin, 3 months"), ("image", 300, 120, "AAPL, 1m (+3.8%)")])
    card = WB.Card.from_json({"title": "X", "blocks": [{"type": "chart", "quote": {"kind": "stock", "symbol": "ZZZZ"}}]})
    card.resolve(card.waiting()[0], None, MK.NO_DATA)
    check("whiteboard: a quote that fails is left out, the note says why",
          card.notes == [f"block 1 (chart): chart not shown: {MK.NO_DATA}"] and not card.blocks)
    fresh()
    return out


if __name__ == "__main__":
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    where = run(check, sys.argv[1] if len(sys.argv) > 1 else None)
    print("pictures in", where)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)
