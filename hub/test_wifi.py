"""The Wi-Fi link against a stand-in board on this PC (no Wi-Fi needed).

With --board (hub stopped, cable plugged): the real firmware must derive the same keys and cipher stream.
"""
import os, queue, socket, struct, sys, threading, time

import wifilink

token = bytes([0x11]) * 32
failures = []


def check(name, ok):
    print("ok  " if ok else "FAIL", name)
    failures.extend([] if ok else [name])


def exact(sock, n):
    data = b""
    while len(data) < n:
        data += sock.recv(n - len(data))
    return data


def fake_board(server, key, result):
    s, _ = server.accept()
    nonce = os.urandom(16)
    s.sendall(b"RAOUL1" + nonce)
    reply = exact(s, 48)
    hub_nonce = reply[:16]
    if reply[16:] != wifilink.proof(key, "hub", nonce, hub_nonce):
        result["refused"] = True
        return s.close()
    s.sendall(wifilink.proof(key, "board", hub_nonce, nonce))
    tx, rx = wifilink.stream(key, "b2h", nonce, hub_nonce), wifilink.stream(key, "h2b", nonce, hub_nonce)
    frame = b"\xa5\x5aH" + struct.pack("<I", 5) + b"hello"
    s.sendall(tx.update(frame[:3]))
    s.sendall(tx.update(frame[3:]))
    result["got"] = rx.update(exact(s, 7))
    time.sleep(0.5)
    s.close()


def against_stand_in():
    for name, board_key in (("right token", token), ("wrong token", bytes(32))):
        server = socket.create_server(("127.0.0.1", 0))
        result = {}
        t = threading.Thread(target=fake_board, args=(server, board_key, result), daemon=True)
        t.start()
        link = wifilink.connect({"token": token.hex(), "ip": "127.0.0.1"}, server.getsockname()[1])
        if board_key == token:
            data = b""
            while len(data) < 12:
                data += link.read()
            link.write(b"\xa5\x5a?" + bytes(4))
            t.join(3)
            check("frames decrypt on the PC", data[:3] == b"\xa5\x5aH" and data[-5:] == b"hello")
            check("frames decrypt on the board side", result.get("got") == b"\xa5\x5a?" + bytes(4))
            try:
                while True:
                    link.read()
            except OSError:
                check("a closed board is noticed", True)
        else:
            t.join(3)
            check("a board without the token is refused", link is None and result.get("refused"))
        server.close()


def against_board():
    os.environ["RAOUL_LINK"] = "usb"
    from hub import Board

    board = Board()
    assert board.connected.wait(10), "no board on USB"
    time.sleep(1)
    nonces, text = os.urandom(32), os.urandom(64)
    board.send("K", nonces + text)
    out = board.checks.get(timeout=5)
    a, b = nonces[:16], nonces[16:]
    check("board and PC derive the same proof", out[:32] == wifilink.proof(token, "hub", a, b))
    check("board and PC cipher streams match", out[32:] == wifilink.stream(token, "h2b", a, b).update(text))
    board.send("?")
    print("    board says:", board.hello.get(timeout=3))
    board.close()


against_board() if "--board" in sys.argv else against_stand_in()
print("FAILED" if failures else "all passed", *failures)
sys.exit(1 if failures else 0)
