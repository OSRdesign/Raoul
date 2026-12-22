"""The web pictures' guards (webimage.py), each one tried: a fake resolver and a fake network, so no test touches the
internet; the pinned TLS connection against a local server with a certificate made here. Quick on its own
(python test_webimage.py); test_logic.py runs it too."""
import io, socket, ssl, struct, sys, tempfile, threading, time, zlib, pathlib

import webimage as WI

PUBLIC = "203.0.114.7"  # stands for a public address in the fakes (any global one would do; nothing connects to it)
PUBLIC6 = "2606:4700:4700::1234"


def png(size=(40, 20), colour=(200, 40, 40), mode="RGB"):
    from PIL import Image
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, "PNG")
    return out.getvalue()


class Answer:
    """A fake HTTP answer: status, headers, and a body given out in pieces (each after `pause` seconds)."""

    def __init__(self, status=200, headers=None, body=b"", piece=65536, pause=0.0, endless=False):
        self.status, self.headers, self.body = status, {k.lower(): v for k, v in (headers or {}).items()}, body
        self.piece, self.pause, self.endless, self.at, self.closed = piece, pause, endless, 0, False

    def getheader(self, name):
        return self.headers.get(name.lower())

    def read1(self, n):
        if self.pause:
            time.sleep(self.pause)
        if self.endless:
            return b"x" * min(n, self.piece)
        out = self.body[self.at:self.at + min(n, self.piece)]
        self.at += len(out)
        return out

    def close(self):
        self.closed = True


class Net:
    """A fake internet: names to addresses, (host, target) to answers; it records every lookup and connection."""

    def __init__(self, names=None, pages=None):
        self.names, self.pages, self.lookups, self.calls = names or {}, pages or {}, [], []

    def resolve(self, host):
        self.lookups.append(host)
        if host not in self.names:
            raise socket.gaierror("no such name")
        return self.names[host]

    def transport(self, ip, host, target, headers, deadline):
        self.calls.append((ip, host, target, dict(headers)))
        page = self.pages.get((host, target))
        if page is None:
            return Answer(404)
        return page() if callable(page) else page

    def fetch(self, url, deadline=None):
        return WI.fetch(url, self.resolve, self.transport, deadline)


def image_page(body, ctype="image/png", **kw):
    return lambda: Answer(200, {"Content-Type": ctype, "Content-Length": str(len(body))}, body, **kw)


def why(fn):
    """The reason a call is refused, or "ok"."""
    try:
        fn()
        return "ok"
    except WI.Refused as e:
        return str(e)


def run(check):
    from PIL import Image
    red = png()

    # ---- the link itself
    bad_links = ["http://pics.example.com/a.png", "file:///etc/passwd", "data:image/png;base64,iVBORw0KGgo=",
                 "ftp://pics.example.com/a.png", "gopher://pics.example.com/", "javascript:alert(1)",
                 "https://user:pw@pics.example.com/a.png", "https://user@pics.example.com/a.png",
                 "https://pics.example.com:8080/a.png", "https://pics.example.com:80/a.png",
                 "https://pics.example.com:99999/a.png", "https://127.0.0.1/a.png", "https://[::1]/a.png",
                 "https://0x7f.1/a.png", "https://2130706433/a.png", "https://10.0.0.1/a.png", "https://localhost/a.png",
                 "https://printer.local/a.png", "https://router.lan/a.png", "https://pics.example.com/a b.png",
                 "https://pics.example.com\\@evil.com/a.png", "https://pics.example.com/a.png\r\nX: y", "https:///a.png",
                 "https://pics.example.com/a\x00.png", "https://-bad-.example.com/a.png", "https://example/a.png",
                 "https://" + "a" * 2100 + ".com/a.png", "", None, 42, ["https://pics.example.com/a.png"]]
    net = Net({"pics.example.com": [PUBLIC], "evil.com": [PUBLIC]})
    got = {repr(u)[:50]: why(lambda: net.fetch(u)) for u in bad_links}
    check("webimage: http, file, data, ftp, userinfo, another port, IP literals, odd forms, local names, spaces, "
          "backslashes and control characters are refused, nothing looked up or fetched "
          + str({k: v for k, v in got.items() if v != WI.NOT_PUBLIC}),
          all(v == WI.NOT_PUBLIC for v in got.values()) and not net.lookups and not net.calls)
    check("webimage: a good link: host, target, and the link without its fragment",
          WI.check_url(" https://Pics.Example.com:443/a/b%20c.png?x=1&y=2#frag ")
          == ("pics.example.com", "/a/b%20c.png?x=1&y=2", "https://pics.example.com/a/b%20c.png?x=1&y=2")
          and WI.check_url("https://pics.example.com")[1] == "/"
          and WI.check_url("https://pics.example.com/caf\u00e9.png")[1] == "/caf%C3%A9.png")

    # ---- every address must be public
    private = {"lo.example.com": ["127.0.0.1"], "ten.example.com": ["10.1.2.3"], "home.example.com": ["192.168.1.20"],
               "corp.example.com": ["172.16.5.4"], "meta.example.com": ["169.254.169.254"], "lo6.example.com": ["::1"],
               "ll6.example.com": ["fe80::1"], "ula.example.com": ["fc00::1"], "ula2.example.com": ["fd12:3456::1"],
               "cgnat.example.com": ["100.64.0.1"], "mapped.example.com": ["::ffff:127.0.0.1"],
               "mapped10.example.com": ["::ffff:10.0.0.1"], "compat.example.com": ["::7f00:1"],
               "nat64.example.com": ["64:ff9b::7f00:1"], "sixtofour.example.com": ["2002:7f00:1::1"],
               "sitelocal.example.com": ["fec0::1"], "zero.example.com": ["0.0.0.0"], "any6.example.com": ["::"],
               "multi.example.com": ["224.0.0.251"], "bcast.example.com": ["255.255.255.255"],
               "reserved.example.com": ["240.0.0.1"], "docs.example.com": ["192.0.2.10"],
               "mixed.example.com": [PUBLIC, "192.168.1.1"], "mixed6.example.com": [PUBLIC6, "fe80::1%3"],
               "garbage.example.com": ["not an address"], "empty.example.com": []}
    net = Net(private)
    for host in private:
        net.pages[(host, "/a.png")] = image_page(red)
    got = {h: why(lambda h=h: net.fetch(f"https://{h}/a.png")) for h in private}
    want = {h: WI.NO_NAME if h == "empty.example.com" else WI.NOT_PUBLIC for h in private}
    check("webimage: a name with any address that is not public is refused (loopback, private, metadata, link-local, "
          "ULA, CGNAT, IPv4-mapped, NAT64, 6to4, multicast, reserved, one bad among good ones), never connected "
          + str({h: v for h, v in got.items() if v != want[h]}),
          got == want and not net.calls)
    check("webimage: is_global is not enough alone: Python calls these global, the list does not",
          not WI.public("::7f00:1") and not WI.public("64:ff9b::7f00:1") and not WI.public("fec0::1")
          and WI.public(PUBLIC) and WI.public(PUBLIC6) and WI.public("8.8.8.8"))
    check("webimage: a name that does not resolve", why(lambda: net.fetch("https://nowhere.example.com/a.png"))
          == WI.NO_NAME)

    # ---- the connection: to the vetted address, the name for SNI and Host; a neutral request
    net = Net({"pics.example.com": [PUBLIC6, PUBLIC]}, {("pics.example.com", "/a.png?k=v"): image_page(red)})
    body = net.fetch("https://pics.example.com/a.png?k=v")
    ip, host, target, headers = net.calls[0]
    check("webimage: one lookup, the connection to the vetted address, the name only for TLS and Host",
          body == red and net.lookups == ["pics.example.com"] and len(net.calls) == 1 and ip == PUBLIC6
          and host == "pics.example.com" and target == "/a.png?k=v")
    check("webimage: a fixed User-Agent, no cookies, no credentials, no compression",
          headers == WI.HEADERS and headers["User-Agent"] == "RaoulWhiteboard/1.0"
          and not any(k.lower() in ("cookie", "authorization", "referer", "proxy-authorization") for k in headers)
          and headers["Accept-Encoding"] == "identity")
    ctx = WI.tls_context()
    check("webimage: certificate verification is on: CERT_REQUIRED, check_hostname, TLS 1.2 at least",
          ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname and ctx.minimum_version >= ssl.TLSVersion.TLSv1_2)

    # ---- redirects
    def moved(to, status=302):
        return lambda: Answer(status, {"Location": to})

    net = Net({"a.example.com": [PUBLIC], "b.example.com": [PUBLIC], "c.example.com": [PUBLIC],
               "d.example.com": [PUBLIC], "e.example.com": [PUBLIC], "inside.example.com": ["10.0.0.7"]},
              {("a.example.com", "/1"): moved("https://b.example.com/2"),
               ("b.example.com", "/2"): moved("/3", 301),
               ("b.example.com", "/3"): moved("https://c.example.com/4", 307),
               ("c.example.com", "/4"): image_page(red),
               ("a.example.com", "/in"): moved("https://inside.example.com/x.png"),
               ("a.example.com", "/http"): moved("http://b.example.com/x.png"),
               ("a.example.com", "/port"): moved("https://b.example.com:8443/x.png"),
               ("a.example.com", "/loop"): moved("https://b.example.com/loop"),
               ("b.example.com", "/loop"): moved("https://a.example.com/loop#again"),
               ("a.example.com", "/r1"): moved("https://b.example.com/r2"),
               ("b.example.com", "/r2"): moved("https://c.example.com/r3"),
               ("c.example.com", "/r3"): moved("https://d.example.com/r4"),
               ("d.example.com", "/r4"): moved("https://e.example.com/r5"),
               ("e.example.com", "/r5"): image_page(red),
               ("a.example.com", "/nowhere"): lambda: Answer(302, {})})
    check("webimage: up to 3 redirects are followed, a relative one too", why(lambda: net.fetch("https://a.example.com/1")) == "ok")
    net.calls.clear()
    check("webimage: a redirect to a private address is refused, never connected",
          why(lambda: net.fetch("https://a.example.com/in")) == WI.NOT_PUBLIC
          and [c[1] for c in net.calls] == ["a.example.com"])
    check("webimage: a redirect to http or another port is refused",
          why(lambda: net.fetch("https://a.example.com/http")) == WI.NOT_PUBLIC
          and why(lambda: net.fetch("https://a.example.com/port")) == WI.NOT_PUBLIC)
    check("webimage: a redirect loop is refused", why(lambda: net.fetch("https://a.example.com/loop")) == WI.LOOP)
    check("webimage: more than 3 redirects are refused", why(lambda: net.fetch("https://a.example.com/r1")) == WI.TOO_MANY)
    check("webimage: a redirect without a Location, an error status",
          why(lambda: net.fetch("https://a.example.com/nowhere")) == "the site answered 302"
          and why(lambda: net.fetch("https://a.example.com/missing")) == "the site answered 404")

    # ---- size, type, time
    big = b"\0" * (WI.MAX_BYTES + 1)
    net = Net({"p.example.com": [PUBLIC]}, {
        ("p.example.com", "/said-big"): lambda: Answer(200, {"Content-Type": "image/png",
                                                             "Content-Length": str(WI.MAX_BYTES + 1)}, red),
        ("p.example.com", "/is-big"): lambda: Answer(200, {"Content-Type": "image/png"}, big),
        ("p.example.com", "/endless"): lambda: Answer(200, {"Content-Type": "image/jpeg"}, endless=True),
        ("p.example.com", "/html"): image_page(red, "text/html"),
        ("p.example.com", "/notype"): lambda: Answer(200, {}, red),
        ("p.example.com", "/svg"): image_page(b"<svg/>", "image/svg+xml"),
        ("p.example.com", "/liar"): image_page(b"<html><body>not a picture</body></html>", "image/png"),
        ("p.example.com", "/slow"): lambda: Answer(200, {"Content-Type": "image/png"}, red, piece=10, pause=0.1),
        ("p.example.com", "/ok"): image_page(red, "image/png; charset=binary")})
    check("webimage: a body over 3 MB is refused, said or not, endless too",
          why(lambda: net.fetch("https://p.example.com/said-big")) == WI.TOO_BIG
          and why(lambda: net.fetch("https://p.example.com/is-big")) == WI.TOO_BIG
          and why(lambda: net.fetch("https://p.example.com/endless")) == WI.TOO_BIG)
    check("webimage: a type that is not jpeg, png, webp or gif is refused (html, none, svg)",
          all(why(lambda p=p: net.fetch("https://p.example.com/" + p)) == WI.NOT_IMAGE for p in ("html", "notype", "svg")))
    check("webimage: a body that is not a picture under an image type is refused when decoded",
          why(lambda: WI.picture(net.fetch("https://p.example.com/liar"))) == WI.NOT_IMAGE)
    began = time.monotonic()
    slow = why(lambda: net.fetch("https://p.example.com/slow", deadline=time.monotonic() + 0.5))
    check("webimage: a body that trickles in is cut at the deadline", slow == WI.TIMED_OUT and time.monotonic() - began < 1.0)

    def stuck(*a):
        raise socket.timeout("timed out")

    check("webimage: a connection that times out", why(lambda: WI.fetch("https://p.example.com/ok", net.resolve, stuck))
          == WI.TIMED_OUT)

    def refused(*a):
        raise ConnectionRefusedError

    check("webimage: a site that cannot be reached",
          why(lambda: WI.fetch("https://p.example.com/ok", net.resolve, refused)) == WI.UNREACHABLE)

    def bad_cert(*a):
        raise ssl.SSLCertVerificationError("certificate verify failed")

    check("webimage: a certificate that does not verify",
          why(lambda: WI.fetch("https://p.example.com/ok", net.resolve, bad_cert)) == WI.BAD_CERT)

    # ---- decoding
    from PIL import Image
    bomb = bytearray(png((10, 10)))
    bomb[16:24] = struct.pack(">II", 60000, 60000)  # IHDR width and height, then its CRC again
    bomb[29:33] = struct.pack(">I", zlib.crc32(bytes(bomb[12:29])))
    began = time.monotonic()
    check("webimage: a decompression bomb (a tiny PNG that says 60000x60000) is refused before decoding",
          why(lambda: WI.picture(bytes(bomb))) == WI.TOO_BIG and time.monotonic() - began < 1)
    big_png = io.BytesIO()
    Image.new("L", (5000, 4200)).save(big_png, "PNG")  # 21 MP of black: small as a file
    check("webimage: more than 20 megapixels is refused, however small the file",
          len(big_png.getvalue()) < WI.MAX_BYTES and why(lambda: WI.picture(big_png.getvalue())) == WI.TOO_BIG)
    check("webimage: Pillow's own bomb limit is lowered too", Image.MAX_IMAGE_PIXELS <= WI.MAX_PIXELS)
    frames = io.BytesIO()
    Image.new("RGB", (30, 30), (255, 0, 0)).save(frames, "GIF", save_all=True, duration=100, loop=0,
                                                 append_images=[Image.new("RGB", (30, 30), (0, 255, 0))])
    gif = WI.picture(frames.getvalue())
    check("webimage: an animated GIF gives its first frame, enlarged at most 2x",
          gif.size == (60, 60) and gif.getpixel((30, 30))[0] > 200 and gif.getpixel((30, 30))[1] < 50)
    upright = Image.new("RGB", (200, 100), (255, 0, 0))
    upright.paste((0, 0, 255), (100, 0, 200, 100))  # left red, right blue
    exif = Image.Exif()
    exif[0x0112] = 6  # shown turned 90 degrees clockwise: the left half on top
    jpg = io.BytesIO()
    upright.save(jpg, "JPEG", exif=exif, quality=95)
    turned = WI.picture(jpg.getvalue())
    top, bottom = turned.getpixel((turned.width // 2, 10)), turned.getpixel((turned.width // 2, turned.height - 10))
    check("webimage: an EXIF-rotated JPEG is turned upright, then fitted to 160 px high",
          turned.size == (80, 160) and top[0] > 200 and top[2] < 60 and bottom[2] > 200 and bottom[0] < 60)
    see_through = Image.new("RGBA", (100, 50), (255, 255, 255, 0))
    see_through.paste((255, 255, 255, 255), (50, 0, 100, 50))
    clear = io.BytesIO()
    see_through.save(clear, "PNG")
    flat = WI.picture(clear.getvalue())
    check("webimage: transparency is laid on the board's dark background, RGB out",
          flat.mode == "RGB" and flat.size == (200, 100) and flat.getpixel((10, 50)) == WI.BG
          and flat.getpixel((190, 50)) == (255, 255, 255))
    wide = io.BytesIO()
    Image.new("RGB", (3000, 1000), (10, 120, 200)).save(wide, "JPEG")
    check("webimage: a large JPEG is fitted into 300x160, its shape kept; WebP decodes too",
          WI.picture(wide.getvalue()).size == (300, 100) and WI.picture(_webp()).size == (80, 40))
    check("webimage: only JPEG, PNG, WebP and GIF are decoded (a BMP is not, nor nothing at all)",
          why(lambda: WI.picture(_bmp())) == WI.NOT_IMAGE and why(lambda: WI.picture(b"")) == WI.NOT_IMAGE)

    # ---- several at once, one deadline, the log
    lines = []
    hang = threading.Event()
    net = Net({"p.example.com": [PUBLIC], "q.example.com": [PUBLIC]},
              {("p.example.com", "/a.png?token=secret123"): image_page(red),
               ("q.example.com", "/hang.png"): lambda: hang.wait(5) and None})
    began = time.monotonic()
    got = WI.fetch_all(["https://p.example.com/a.png?token=secret123", "https://q.example.com/hang.png",
                        "http://p.example.com/a.png", "https://10.0.0.1/a.png", None],
                       timeout=0.5, resolver=net.resolve, transport=net.transport,
                       log=lambda *a, **k: lines.append(" ".join(map(str, a))))
    took = time.monotonic() - began
    hang.set()
    check("webimage: all of a card's pictures side by side, one deadline; one stuck is 'timed out', the others stand",
          [g[1] for g in got] == [None, WI.TIMED_OUT, WI.NOT_PUBLIC, WI.NOT_PUBLIC, WI.NOT_PUBLIC]
          and got[0][0].size == (80, 40) and took < 2.0)
    check("webimage: the log names the host only, never the path or query",
          len(lines) == 5 and "p.example.com" in lines[0] and not any("secret123" in x or "/a.png" in x for x in lines))

    _tls(check)


def _webp():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (40, 20), (0, 200, 0)).save(out, "WEBP")
    return out.getvalue()


def _bmp():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (4, 4)).save(out, "BMP")
    return out.getvalue()


# ---- the real transport against a local TLS server: pinned address, SNI and certificate for the name
def _cert(names, key_out, cert_out):
    """A self-signed certificate for these names, its PEM."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    key_out.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    cert_out.write_bytes(pem)
    return pem.decode()


class _Server:
    """One local TLS server on 127.0.0.1: records the SNI and the request it got; answers `reply`, or stalls."""

    def __init__(self, cert, key, reply=b"", stall=False, trickle=False):
        self.sni, self.request, self.reply, self.stall, self.trickle = None, b"", reply, stall, trickle
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(cert, key)
        self.ctx.sni_callback = lambda sock, name, ctx: setattr(self, "sni", name)
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        with conn:
            if self.stall:  # a handshake that never comes
                self.stop.wait(5)
                return
            try:
                with self.ctx.wrap_socket(conn, server_side=True) as tls:
                    while b"\r\n\r\n" not in self.request:
                        self.request += tls.recv(4096)
                    if self.trickle:
                        tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n")
                        while not self.stop.wait(0.05):
                            tls.sendall(b"x")
                    tls.sendall(self.reply)
            except (OSError, ssl.SSLError):
                pass

    def close(self):
        self.stop.set()
        self.sock.close()


def _tls(check):
    try:
        import cryptography  # noqa: F401 (requirements.txt has it; without it this part is skipped)
    except ImportError:
        check("webimage: the TLS checks need the cryptography package (skipped)", True)
        return
    tmp = pathlib.Path(tempfile.mkdtemp())
    pem = _cert(["img.example.test"], tmp / "key.pem", tmp / "cert.pem")
    _cert(["other.example.test"], tmp / "key2.pem", tmp / "cert2.pem")
    red = png()
    reply = (b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
             % len(red)) + red
    target = "/pic.png?q=1"

    def get(server, context, seconds=3.0):
        a = WI.https("127.0.0.1", "img.example.test", target, dict(WI.HEADERS), time.monotonic() + seconds,
                     port=server.port, context=context)
        try:
            body = b""
            while True:
                piece = a.read1(65536)
                if not piece:
                    return a.status, body
                body += piece
        finally:
            a.close()

    s = _Server(tmp / "cert.pem", tmp / "key.pem", reply)
    try:
        get(s, None)
        default = "connected"
    except ssl.SSLCertVerificationError:
        default = "refused"
    finally:
        s.close()
    check("webimage: the real transport refuses a certificate the system does not trust (verification is on)",
          default == "refused")
    trusting = WI.tls_context()
    trusting.load_verify_locations(cadata=pem)
    s = _Server(tmp / "cert.pem", tmp / "key.pem", reply)
    try:
        status, body = get(s, trusting)
    finally:
        s.close()
    head = s.request.decode("latin-1")
    check("webimage: the real transport connects to the given address, with the name as SNI, certificate name and Host",
          status == 200 and body == red and s.sni == "img.example.test"
          and f"Host: img.example.test:{s.port}\r\n" in head and head.startswith(f"GET {target} HTTP/1.1\r\n")
          and "User-Agent: RaoulWhiteboard/1.0\r\n" in head and "Cookie" not in head)
    s = _Server(tmp / "cert2.pem", tmp / "key2.pem", reply)  # trusted, but for another name
    other = WI.tls_context()
    other.load_verify_locations(cadata=(tmp / "cert2.pem").read_text())
    try:
        get(s, other)
        wrong = "connected"
    except ssl.SSLCertVerificationError:
        wrong = "refused"
    finally:
        s.close()
    check("webimage: a valid certificate for another name is refused", wrong == "refused")
    for kind in ("stall", "trickle"):
        s = _Server(tmp / "cert.pem", tmp / "key.pem", reply, **{kind: True})
        began = time.monotonic()
        try:
            get(s, trusting, seconds=0.6)
            ended = "finished"
        except (OSError, TimeoutError, ssl.SSLError):
            ended = "cut"
        took = time.monotonic() - began
        s.close()
        check(f"webimage: the real transport is cut at the deadline: a {'handshake that never comes' if kind == 'stall' else 'body that trickles forever'}",
              ended == "cut" and took < 1.5)


if __name__ == "__main__":
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    run(check)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)
