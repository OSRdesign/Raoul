"""How often his own brain ("home") puts an answer's detail on the whiteboard: one record per turn that reached it.

A turn begins when the hub routes something the user said to the brain, gathers the brain's spoken reply (only its
number of words) and whether it called the board tool (and with how many pictures), and ends when the brain says it
has answered, when the next turn begins, or after IDLE seconds of quiet. Kept: the last KEEP turns in memory and in
the file, and running totals. A record is only {t: unix time, len: word bucket, board: bool, pics: int}; nothing
that was said or shown is ever stored.

    s = BoardStats(path); s.begin(); s.said("It is 12 degrees."); s.board(1); s.end(); s.stats()
"""
import collections, json, os, threading, time

BUCKETS = ("0-8", "9-20", "21+")  # words in the spoken reply
KEEP = 200
RECENT = 50
IDLE = 300  # a turn left open this long (the brain never said it was done) is counted as it is


def bucket(words):
    return BUCKETS[0] if words <= 8 else BUCKETS[1] if words <= 20 else BUCKETS[2]


def _rate(turns, board):
    return round(board / turns, 3) if turns else None


class BoardStats:
    def __init__(self, path, keep=KEEP, clock=time.time):
        self.path, self.clock = path, clock
        self.lock = threading.Lock()
        self.turns = collections.deque(maxlen=keep)
        self.totals = self._empty()
        self.open = None  # {at, last, words, board, pics}
        self._load()

    @staticmethod
    def _empty():
        return {"turns": 0, "board": 0, "pictures": 0, "by_len": {b: {"turns": 0, "board": 0} for b in BUCKETS}}

    @staticmethod
    def _record(r):
        """A record from the file, rebuilt from its four fields only (anything else in it is dropped), or None."""
        if not isinstance(r, dict):
            return None
        t, n, b, p = r.get("t"), r.get("len"), r.get("board"), r.get("pics")
        if not (isinstance(t, int) and n in BUCKETS and isinstance(b, bool) and isinstance(p, int) and 0 <= p <= 99):
            return None
        return {"t": t, "len": n, "board": b, "pics": p}

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for r in data.get("turns") or []:
            r = self._record(r)
            if r:
                self.turns.append(r)
        tot = data.get("totals")
        num = lambda v: v if isinstance(v, int) and v >= 0 else 0
        if isinstance(tot, dict):
            self.totals["turns"], self.totals["board"] = num(tot.get("turns")), num(tot.get("board"))
            self.totals["pictures"] = num(tot.get("pictures"))
            by = tot.get("by_len") if isinstance(tot.get("by_len"), dict) else {}
            for b in BUCKETS:
                one = by.get(b) if isinstance(by.get(b), dict) else {}
                self.totals["by_len"][b] = {"turns": num(one.get("turns")), "board": num(one.get("board"))}

    def _save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            tmp.write_text(json.dumps({"turns": list(self.turns), "totals": self.totals}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            print("board stats not saved:", e, flush=True)

    def _close(self):
        """The open turn counted and saved (the lock held)."""
        o, self.open = self.open, None
        if o is None:
            return
        r = {"t": int(o["at"]), "len": bucket(o["words"]), "board": o["board"], "pics": min(99, o["pics"])}
        self.turns.append(r)
        self.totals["turns"] += 1
        self.totals["board"] += r["board"]
        self.totals["pictures"] += r["pics"]
        self.totals["by_len"][r["len"]]["turns"] += 1
        self.totals["by_len"][r["len"]]["board"] += r["board"]
        self._save()

    def begin(self):
        """Something the user said went to the brain: a new turn (the one before is counted first)."""
        with self.lock:
            self._close()
            now = self.clock()
            self.open = {"at": now, "last": now, "words": 0, "board": False, "pics": 0}

    def said(self, text):
        """A sentence of the brain's spoken reply: only its number of words is kept."""
        with self.lock:
            if self.open:
                self.open["words"] += len(str(text).split())
                self.open["last"] = self.clock()

    def board(self, pictures=0):
        """The brain called the board tool in this turn."""
        with self.lock:
            if self.open:
                self.open["board"] = True
                self.open["pics"] += max(0, int(pictures))
                self.open["last"] = self.clock()

    def end(self):
        """The brain has finished its answer."""
        with self.lock:
            self._close()

    def stats(self):
        """Totals, the rate over the last RECENT turns, and by length of the spoken reply."""
        with self.lock:
            if self.open and self.clock() - self.open["last"] > IDLE:
                self._close()
            recent = list(self.turns)[-RECENT:]
            t = self.totals
            return {"turns": t["turns"], "with_board": t["board"], "rate": _rate(t["turns"], t["board"]),
                    "pictures": t["pictures"],
                    "last": {"turns": len(recent), "with_board": sum(r["board"] for r in recent),
                             "rate": _rate(len(recent), sum(r["board"] for r in recent))},
                    "by_length": {b: {"turns": t["by_len"][b]["turns"], "with_board": t["by_len"][b]["board"],
                                      "rate": _rate(t["by_len"][b]["turns"], t["by_len"][b]["board"])}
                                  for b in BUCKETS},
                    "open": self.open is not None}
