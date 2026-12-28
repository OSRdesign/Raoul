"""The Wi-Fi side of the board link: dial the board, prove the pairing token both ways, then AES-128-CTR.

wifi.json (made by wifi_setup.py) holds the pairing token and where the board was last seen.
"""
import hashlib, hmac, json, os, pathlib, select, socket

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# each board has its own pairing
# RAOUL_WIFI_FILE: the pairing of a second board on the same server (an M5Stack Core2 beside a Freenove board, which
# both say RAOUL_BOARD=core2): its own file, so pairing one never overwrites the other
FILE = pathlib.Path(__file__).parent / (os.environ.get("RAOUL_WIFI_FILE") or
                                        ("wifi-core2.json" if os.environ.get("RAOUL_BOARD") == "core2" else "wifi.json"))
PORT = 8766


def proof(token, label, a, b):
    return hmac.new(token, label.encode() + a + b, hashlib.sha256).digest()


def stream(token, label, board_nonce, hub_nonce):
    key = proof(token, label, board_nonce, hub_nonce)[:16]
    return Cipher(algorithms.AES(key), modes.CTR(bytes(16))).encryptor()


def config():
    try:
        c = json.loads(FILE.read_text())
        return c if c.get("token") else None
    except (OSError, ValueError):
        return None


class WifiLink:
    def __init__(self, sock, send_cipher, recv_cipher):
        self.sock, self.tx, self.rx = sock, send_cipher, recv_cipher
        self.name = "Wi-Fi " + sock.getpeername()[0]

    def read(self):
        """Some bytes, b"" after a second of silence; raises when the board is gone."""
        if not select.select([self.sock], [], [], 1)[0]:
            self.quiet += 1
            if self.quiet > 5:  # the mic never stops, so silence means a dead link
                raise OSError("no data from the board")
            return b""
        data = self.sock.recv(65536)
        if not data:
            raise OSError("the board closed the link")
        self.quiet = 0
        return self.rx.update(data)

    quiet = 0

    def write(self, data):
        try:
            self.sock.sendall(self.tx.update(data))
        except OSError:
            self.sock.close()  # half a frame went out: only a new link can recover
            raise

    def close(self):
        self.sock.close()


def _exact(sock, n):
    data = b""
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise OSError("closed during the handshake")
        data += part
    return data


def handshake(sock, token):
    hello = _exact(sock, 22)
    if hello[:6] != b"RAOUL1":
        raise OSError("that is not a Raoul board")
    board_nonce, mine = hello[6:], os.urandom(16)
    sock.sendall(mine + proof(token, "hub", board_nonce, mine))
    if not hmac.compare_digest(_exact(sock, 32), proof(token, "board", mine, board_nonce)):
        raise OSError("the board does not know the pairing token")
    return WifiLink(sock, stream(token, "h2b", board_nonce, mine), stream(token, "b2h", board_nonce, mine))


def connect(cfg=None, port=PORT):
    """Try the last known address, then raoul.local. Returns a link or None."""
    cfg = cfg or config()
    if not cfg:
        return None
    token = bytes.fromhex(cfg["token"])
    for host in [h for h in (cfg.get("ip"), "raoul-core2.local" if os.environ.get("RAOUL_BOARD") == "core2" else "raoul.local") if h]:
        sock = None
        try:
            sock = socket.create_connection((host, port), timeout=3)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            link = handshake(sock, token)
            sock.settimeout(12)  # for sending: the board pauses while it writes new firmware
            if cfg.get("ip") != sock.getpeername()[0] and FILE.exists():
                FILE.write_text(json.dumps({**cfg, "ip": sock.getpeername()[0]}))
            return link
        except OSError:
            if sock:
                sock.close()
    return None
