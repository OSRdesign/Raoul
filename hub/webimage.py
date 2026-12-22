"""Pictures from the web for a whiteboard card: the brain gives a link, the hub fetches the picture itself.

Everything the brain supplies is untrusted (anyone within earshot can talk to it, and it reads the web), so a link is
only a request the hub may refuse. docs/WHITEBOARD.md, "Image fetching: threat model and guards", is the list; here:

- the link: https only, port 443, no user:password@, a plain DNS name (no IP literal, no odd number forms such as
  0x7f.1), no whitespace, control characters or backslashes, at most 2048 characters
- the name is resolved here, once; EVERY address it has must be globally routable (ipaddress is_global and none of
  loopback, private, link-local, CGNAT, multicast, reserved, unspecified, site-local, IPv4-mapped/compatible,
  NAT64, 6to4, Teredo, ULA: BLOCKED below), else the link is refused
- the connection goes to that vetted address (no second lookup, so no DNS rebinding), with the original name as TLS
  SNI, as the name the certificate is checked against (verification always on, system CAs) and as the Host header
- redirects are followed by hand, at most MAX_REDIRECTS, each new link checked from scratch by the same rules
- no cookies, no credentials, no proxy, a fixed User-Agent, Accept-Encoding: identity
- the whole fetch has one deadline, held by a watchdog that cuts the socket whatever the server does; the body is
  streamed up to MAX_BYTES
- Content-Type must be image/jpeg, png, webp or gif, AND the bytes must decode with Pillow as one of those formats,
  at most MAX_PIXELS before anything is decoded, first frame only
- never written to disk; only the host name is logged, never the path or query

    got = fetch_all(["https://upload.wikimedia.org/..."])   # [(PIL image fitted to 300x160, None) or (None, why)]
"""
import http.client, io, ipaddress, re, socket, ssl, threading, time, urllib.parse

MAX_URL = 2048
MAX_BYTES = 3 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_REDIRECTS = 3
DEADLINE = 8.0           # seconds for all the pictures of a card, fetched side by side
BOX = (300, 160)         # whiteboard.IMAGE_W, IMAGE_H
UPSCALE = 2.0            # a small picture is enlarged at most this much
BG = (7, 9, 13)          # whiteboard COLOURS["bg"]: what shows through a transparent picture
TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
USER_AGENT = "RaoulWhiteboard/1.0"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "image/jpeg, image/png, image/webp, image/gif",
           "Accept-Encoding": "identity", "Connection": "close"}
REDIRECT = (301, 302, 303, 307, 308)

# the reasons a picture is not shown, in plain words (the brain reads them and tries another link or goes on)
NOT_PUBLIC = "not a public https address"
TOO_BIG = "too big"
NOT_IMAGE = "not an image"
TIMED_OUT = "timed out"
NO_NAME = "that address does not exist"
UNREACHABLE = "the site could not be reached"
BAD_CERT = "the site's certificate is not valid"
TOO_MANY = "redirected too often"
LOOP = "redirect loop"

# a DNS name: letters, digits and hyphens in labels, at least two labels, the last one not all digits
HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?=[a-z0-9-]*[a-z])[a-z0-9-]{2,63}")
LOCAL_NAMES = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home", ".corp", ".private", ".arpa",
               ".onion", ".test", ".invalid", ".example")
# beyond is_global, which in Python 3.12 still calls ::7f00:1, 64:ff9b::7f00:1 and fec0::1 global
BLOCKED = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
    "192.0.2.0/24", "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
    "224.0.0.0/4", "240.0.0.0/4", "255.255.255.255/32",
    "::/8",               # unspecified, loopback, IPv4-compatible and IPv4-mapped (::ffff:0:0/96)
    "64:ff9b::/96", "64:ff9b:1::/48",   # NAT64: an IPv4 address inside
    "100::/64", "2001::/23", "2001:db8::/32", "2002::/16",   # discard, IETF (Teredo 2001::/32), docs, 6to4
    "fc00::/7", "fe80::/10", "fec0::/10", "ff00::/8")]
_SAFE = "".join(chr(c) for c in range(0x21, 0x7F))  # printable ASCII stays as it is; anything else is %-encoded

try:  # Pillow's own bomb check as a second line behind picture()'s: it warns above this and refuses above twice it.
    from PIL import Image as _Image  # The hub's other pictures (camera 5 MP, cards) are far below.
    _Image.MAX_IMAGE_PIXELS = min(_Image.MAX_IMAGE_PIXELS or MAX_PIXELS, MAX_PIXELS)
except ImportError:
    pass


class Refused(Exception):
    """A picture that is not shown; str() is the reason in plain words."""


def public(ip):
    """True for an address on the public internet, and only then."""
    if isinstance(ip, str):
        ip = ipaddress.ip_address(ip)
    if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.is_site_local):
        return False
    if not ip.is_global or ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast \
            or ip.is_reserved or ip.is_unspecified:
        return False
    return not any(ip in n for n in BLOCKED if n.version == ip.version)


def check_url(url):
    """(host, request target, the link without its fragment) of an https link the hub may fetch, else Refused."""
    if not isinstance(url, str):
        raise Refused(NOT_PUBLIC)
    url = url.strip()
    if not url or len(url) > MAX_URL or "\\" in url or any(ord(c) < 0x21 or 0x7F <= ord(c) <= 0x9F for c in url) \
            or any(c.isspace() for c in url):
        raise Refused(NOT_PUBLIC)
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
        host = p.hostname
    except ValueError:  # a bad port, a netloc that NFKC-normalises to /?#@:
        raise Refused(NOT_PUBLIC)
    if p.scheme.lower() != "https" or "@" in p.netloc or p.username is not None or p.password is not None \
            or port not in (None, 443) or not host:
        raise Refused(NOT_PUBLIC)
    try:
        host = host.encode("idna").decode("ascii").lower().rstrip(".")
    except (UnicodeError, ValueError):
        raise Refused(NOT_PUBLIC)
    if not HOST.fullmatch(host) or host == "localhost" or host.endswith(LOCAL_NAMES):
        raise Refused(NOT_PUBLIC)
    path = p.path or "/"
    target = urllib.parse.quote(path + ("?" + p.query if p.query else ""), safe=_SAFE)
    return host, target, urllib.parse.urlunsplit(("https", host, path, p.query, ""))


def resolve(host):
    """Every address of a name (the system's resolver; tests give their own)."""
    infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos if i[0] in (socket.AF_INET, socket.AF_INET6)]


def vet(host, resolver):
    """The addresses of host, each one public; one that is not refuses the whole name (no picking the good one)."""
    try:
        found = list(resolver(host) or [])
    except (OSError, UnicodeError, ValueError):
        raise Refused(NO_NAME)
    if not found:
        raise Refused(NO_NAME)
    out = []
    for a in found:
        try:
            ip = ipaddress.ip_address(str(a).split("%", 1)[0])
        except ValueError:
            raise Refused(NOT_PUBLIC)
        if not public(ip):
            raise Refused(NOT_PUBLIC)
        out.append(str(ip))
    return list(dict.fromkeys(out))


def tls_context():
    """Certificates checked against the system's CAs and the host name; never turned off."""
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    return ctx


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to one vetted address, the name only for SNI, the certificate and the Host header: no lookup here."""

    def __init__(self, host, ip, port, timeout, context):
        super().__init__(host, port, timeout=timeout, context=context)
        self.ip = ip

    def connect(self):
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        # the handshake once self.sock is set, so that the watchdog can cut it too
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host, do_handshake_on_connect=False)
        self.sock.do_handshake()


class _Answer:
    """The answer of a pinned connection; each read waits at most until the deadline, and a watchdog cuts the
    socket then whatever the server does (a trickle of bytes, a handshake that never ends)."""

    def __init__(self, conn, deadline, timer):
        self.conn, self.deadline, self.timer, self.resp = conn, deadline, timer, None

    def _wait(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        if self.conn.sock:
            self.conn.sock.settimeout(left)

    def start(self, target, headers):
        self.conn.connect()
        self._wait()
        self.conn.putrequest("GET", target, skip_accept_encoding=True)
        for k, v in headers.items():
            self.conn.putheader(k, v)
        self.conn.endheaders()
        self._wait()
        self.resp = self.conn.getresponse()
        self.status = self.resp.status
        return self

    def getheader(self, name):
        return self.resp.getheader(name)

    def read1(self, n):
        self._wait()
        return self.resp.read1(n)

    def close(self):
        self.timer.cancel()
        if self.resp is not None:
            self.resp.close()
        self.conn.close()


def https(ip, host, target, headers, deadline, port=443, context=None):
    """GET target from host at the address ip (already vetted): an answer with .status, .getheader(), .read1(n),
    .close(). port and context are for the tests (a local server, its own CA); the hub always uses 443 and
    tls_context()."""
    conn = _Pinned(host, ip, port, max(0.05, deadline - time.monotonic()), context or tls_context())

    def cut():  # the socket's own shutdown, not SSLSocket.shutdown: that one changes state another thread is using
        s = conn.sock
        if s is not None:
            try:
                socket.socket.shutdown(s, socket.SHUT_RDWR)
            except OSError:
                pass

    timer = threading.Timer(max(0.0, deadline - time.monotonic()), cut)
    timer.daemon = True
    timer.start()
    answer = _Answer(conn, deadline, timer)
    try:
        return answer.start(target, headers)
    except BaseException:
        answer.close()
        raise


def _ask(ips, host, target, transport, deadline):
    """The answer of the first vetted address that answers."""
    why = UNREACHABLE
    for ip in ips[:2]:
        if time.monotonic() >= deadline:
            raise Refused(TIMED_OUT)
        try:
            return transport(ip, host, target, dict(HEADERS), deadline)
        except ssl.SSLCertVerificationError:
            raise Refused(BAD_CERT)
        except (TimeoutError, socket.timeout):
            raise Refused(TIMED_OUT)
        except (OSError, http.client.HTTPException, ValueError):
            if time.monotonic() >= deadline:
                raise Refused(TIMED_OUT)
    raise Refused(why)


def _media(value):
    return (value or "").split(";", 1)[0].strip().lower()


def fetch(url, resolver=resolve, transport=https, deadline=None):
    """The bytes of the picture at url, every guard of the module's doc applied, else Refused."""
    deadline = deadline or time.monotonic() + DEADLINE
    seen = set()
    for hop in range(MAX_REDIRECTS + 1):
        host, target, plain = check_url(url)
        if plain in seen:
            raise Refused(LOOP)
        seen.add(plain)
        ips = vet(host, resolver)
        resp = _ask(ips, host, target, transport, deadline)
        try:
            if resp.status in REDIRECT:
                where = resp.getheader("Location")
                if not where:
                    raise Refused(f"the site answered {resp.status}")
                url = urllib.parse.urljoin(plain, where.strip())
                continue
            if resp.status != 200:
                raise Refused(f"the site answered {int(resp.status)}")
            if _media(resp.getheader("Content-Type")) not in TYPES:
                raise Refused(NOT_IMAGE)
            length = (resp.getheader("Content-Length") or "").strip()
            if length.isdigit() and int(length) > MAX_BYTES:
                raise Refused(TOO_BIG)
            body = bytearray()
            while True:
                if time.monotonic() >= deadline:
                    raise Refused(TIMED_OUT)
                piece = resp.read1(65536)
                if not piece:
                    return bytes(body)
                body += piece
                if len(body) > MAX_BYTES:
                    raise Refused(TOO_BIG)
        except Refused:
            raise
        except (TimeoutError, socket.timeout):
            raise Refused(TIMED_OUT)
        except (OSError, http.client.HTTPException, ValueError):
            raise Refused(TIMED_OUT if time.monotonic() >= deadline else UNREACHABLE)
        finally:
            try:
                resp.close()
            except Exception:
                pass
    raise Refused(TOO_MANY)


def picture(data, box=BOX):
    """A picture from bytes: decoded by Pillow as JPEG, PNG, WebP or GIF (its first frame), at most MAX_PIXELS,
    turned upright (EXIF), its transparency on the board's background, RGB, fitted to box (enlarged at most 2x)."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data), formats=FORMATS)  # reads the header only
        w, h = im.size
        if w < 1 or h < 1:
            raise Refused(NOT_IMAGE)
        if w * h > MAX_PIXELS:
            raise Refused(TOO_BIG)
        if im.format == "JPEG":
            im.draft("RGB", (box[0] * 2, box[0] * 2))  # decoded at 1/2, 1/4 or 1/8 when that is still large enough
        im.load()  # the first frame only: never seek on
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA", "RGBa", "La") or "transparency" in im.info:
            rgba = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", rgba.size, BG + (255,)), rgba).convert("RGB")
        else:
            im = im.convert("RGB")
        f = min(box[0] / im.width, box[1] / im.height, UPSCALE)
        size = (min(box[0], max(1, round(im.width * f))), min(box[1], max(1, round(im.height * f))))
        return im if size == im.size else im.resize(size, Image.LANCZOS)
    except Refused:
        raise
    except Image.DecompressionBombError:
        raise Refused(TOO_BIG)
    except Exception:  # whatever Pillow makes of bytes that are not a picture
        raise Refused(NOT_IMAGE)


def host_of(url):
    """The host of a link, for the log: never its path or query."""
    try:
        host = urllib.parse.urlsplit(url.strip()).hostname or "?"
    except (ValueError, AttributeError):
        host = "?"
    return re.sub(r"[^a-z0-9.\-]", "?", host)[:80]


def fetch_all(urls, timeout=DEADLINE, resolver=resolve, transport=https, log=print):
    """[(PIL image, None) or (None, reason)] for each link, all fetched side by side; whatever is not done within
    timeout seconds (one deadline for them all, decoding a picture fetched in time gets a moment more) is
    "timed out". Never raises."""
    deadline = time.monotonic() + timeout
    results, lock, closed = [None] * len(urls), threading.Lock(), [False]

    def one(i, url):
        try:
            got = (picture(fetch(url, resolver, transport, deadline)), None)
        except Refused as e:
            got = (None, str(e))
        except Exception:  # never a reason to fail the card
            got = (None, UNREACHABLE)
        with lock:
            if not closed[0]:
                results[i] = got

    threads = [threading.Thread(target=one, args=(i, u), daemon=True) for i, u in enumerate(urls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, deadline + 0.5 - time.monotonic()))
    with lock:
        closed[0] = True
        out = [r or (None, TIMED_OUT) for r in results]
    for u, (im, why) in zip(urls, out):
        log(f"board picture from {host_of(u) if isinstance(u, str) else '?'}: "
            f"{'%dx%d' % im.size if im else why} {time.strftime('%H:%M:%S')}", flush=True)
    return out
