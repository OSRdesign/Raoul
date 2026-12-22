"""The board trigger counter (boardstats.py): turns with and without a board call, the length buckets, the rolling
window, the file (counts only, never words). Quick on its own (python test_boardstats.py); test_logic.py runs it too."""
import json, pathlib, sys, tempfile

import boardstats as BS

SECRET = "Zanzibar marmalade quokka"  # words that must never reach the file


def run(check):
    path = pathlib.Path(tempfile.mkdtemp()) / "board-stats.json"
    now = [1_800_000_000.0]
    s = BS.BoardStats(path, clock=lambda: now[0])
    check("board stats: nothing yet", s.stats()["turns"] == 0 and s.stats()["rate"] is None and not path.exists())
    s.begin()
    s.said(SECRET + ".")
    s.end()
    s.begin()
    s.said("It is twelve degrees and dry " + SECRET)
    s.said("Tomorrow brings rain.")
    s.board(2)
    s.end()
    got = s.stats()
    check("board stats: a turn without a board call and one with it (two pictures), by length",
          [(r["len"], r["board"], r["pics"]) for r in s.turns] == [("0-8", False, 0), ("9-20", True, 2)]
          and got["turns"] == 2 and got["with_board"] == 1 and got["rate"] == 0.5 and got["pictures"] == 2
          and got["by_length"]["0-8"] == {"turns": 1, "with_board": 0, "rate": 0.0}
          and got["by_length"]["9-20"] == {"turns": 1, "with_board": 1, "rate": 1.0} and not got["open"])
    check("board stats: bucket edges 8 | 9, 20 | 21",
          [BS.bucket(n) for n in (0, 8, 9, 20, 21, 400)] == ["0-8", "0-8", "9-20", "9-20", "21+", "21+"])
    s.said("nobody asked")
    s.board(1)
    s.end()
    check("board stats: words or a board call outside a turn count for nothing", s.stats()["turns"] == 2)
    s.begin()
    s.board(1)
    s.begin()  # the next thing said: the turn before is counted (the brain never said it was done)
    check("board stats: a new turn closes the one before", s.stats()["turns"] == 3 and s.turns[-1]["board"]
          and s.stats()["open"])
    now[0] += BS.IDLE + 1
    check("board stats: a turn left open past IDLE is counted when the figures are read",
          s.stats()["turns"] == 4 and not s.stats()["open"] and s.turns[-1]["len"] == "0-8")
    for i in range(250):
        s.begin()
        s.said("word " * (i % 30))
        if i % 5 == 0:
            s.board(1)
        s.end()
    got = s.stats()
    saved = json.loads(path.read_text(encoding="utf-8"))
    check("board stats: the last 200 turns kept (memory and file), totals for all, rate of the last 50",
          len(s.turns) == 200 and len(saved["turns"]) == 200 and got["turns"] == 254
          and got["last"] == {"turns": 50, "with_board": 10, "rate": 0.2}
          and got["with_board"] == 2 + 50)
    text = path.read_text(encoding="utf-8")
    keys = {k for r in saved["turns"] for k in r}
    check("board stats: the file holds counts only: no word said, records of t, len, board, pics",
          not any(w.lower() in text.lower() for w in SECRET.split() + ["degrees", "Tomorrow", "word"])
          and keys == {"t", "len", "board", "pics"} and set(saved) == {"turns", "totals"})
    again = BS.BoardStats(path)
    check("board stats: read back after a restart", again.stats() == {**got, "open": False} and len(again.turns) == 200)
    saved["turns"].append({"t": 1, "len": "0-8", "board": True, "pics": 0, "text": SECRET})
    saved["turns"].append({"t": "x", "len": "0-8", "board": True, "pics": 0})
    saved["totals"]["turns"] = "lots"
    path.write_text(json.dumps(saved), encoding="utf-8")
    odd = BS.BoardStats(path)
    odd.begin()
    odd.end()
    check("board stats: a file edited by hand is read field by field, anything else dropped",
          SECRET.split()[0] not in path.read_text(encoding="utf-8") and odd.stats()["turns"] == 1
          and odd.turns[-2] == {"t": 1, "len": "0-8", "board": True, "pics": 0})
    path.write_text("not json", encoding="utf-8")
    check("board stats: a broken file starts again from nothing", BS.BoardStats(path).stats()["turns"] == 0)


if __name__ == "__main__":
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    run(check)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)
