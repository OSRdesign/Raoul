"""The Raspberry Pi as a thin board: its mic, speaker, screen, LED and button, served over Wi-Fi like the ESP32 boards.

The hub (on a server) dials this port, proves the pairing token both ways, then talks in AES-CTR frames.
The pairing token is 32 random bytes in hex in RAOUL_BOARD_TOKEN (a file, default ~/raoul-pi/board.token).
"""
import hmac, os, pathlib, socket, threading

from softboard import LocalLink
from wifilink import PORT, proof, stream


def handshake(sock, token):
    """The board's side of wifilink.handshake: returns (cipher for bytes in, cipher for bytes out)."""
    nonce = os.urandom(16)
    sock.sendall(b"RAOUL1" + nonce)
    reply = b""
    while len(reply) < 48:
        part = sock.recv(48 - len(reply))
        if not part:
            raise OSError("closed during the handshake")
        reply += part
    hub_nonce = reply[:16]
    if not hmac.compare_digest(reply[16:], proof(token, "hub", nonce, hub_nonce)):
        raise OSError("the hub does not know the pairing token")
    sock.sendall(proof(token, "board", hub_nonce, nonce))
    return stream(token, "h2b", nonce, hub_nonce), stream(token, "b2h", nonce, hub_nonce)


def hang_up(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)  # on Linux close() alone does not wake a thread blocked on the socket
    except OSError:
        pass
    sock.close()


def serve(link=None, port=PORT, token=None):
    token = token or bytes.fromhex(pathlib.Path(os.environ.get("RAOUL_BOARD_TOKEN", "~/raoul-pi/board.token"))
                                   .expanduser().read_text().strip())
    link = link or LocalLink()
    hub = None  # (socket, cipher for bytes out) of the hub connected now

    def pump():  # what the board says goes to the hub, or nowhere when none is connected (the mic never stops)
        while True:
            data = link.read()
            to = hub
            if data and to:
                try:
                    to[0].sendall(to[1].update(data))
                except OSError:
                    hang_up(to[0])  # this also ends the recv below, which forgets the hub

    threading.Thread(target=pump, daemon=True).start()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("", port))
    srv.listen(1)
    print("board waiting on port", port, flush=True)
    while True:
        sock, peer = srv.accept()
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            sock.settimeout(5)
            rx, tx = handshake(sock, token)
            sock.settimeout(20)  # the hub pings every 5 s: a longer silence is a dead hub, and the next one may come in
        except OSError as e:
            print("refused", peer[0], e, flush=True)
            sock.close()
            continue
        # the previous hub is gone by now: only then does this loop accept the next one
        link.buf, link.coming = bytearray(), None  # nor does half a frame of it stay
        hub = sock, tx
        print("hub connected from", peer[0], flush=True)
        try:
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                link.write(rx.update(data))
        except OSError:
            pass
        print("hub gone", flush=True)
        hub = None
        hang_up(sock)


if __name__ == "__main__":
    serve()
