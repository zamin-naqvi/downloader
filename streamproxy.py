"""Local media server for the built-in players.

  /s/<tok>          remote stream proxy (Range requests forwarded upstream in chunks,
                    one kept-alive connection per playback, site headers added)
  /f/<tok>          local file with Range support (formats the engine plays natively)
  /x/<tok>?t=SEC    live FFmpeg conversion to fragmented MP4 for everything else
                    (MKV, AVI, WMV, FLV, HEVC, AC-3, DTS, WMA, APE, ...). Seeking restarts at t.
Nothing in the player ever talks to the site directly, so no ad or tracking scripts load.
"""
import http.client
import mimetypes
import os
import secrets
import socket
import ssl
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHUNK = 2 * 1024 * 1024       # YouTube throttles big ranges, small chunks stay fast
_streams = {}
_lock = threading.Lock()
_ctx = ssl.create_default_context()
_server = None
PORT = 0
FFMPEG = None                  # set by app (bundled path)
SOCKS = None                   # (host, port) when Tor is on: upstream goes through it
NO_WINDOW = 0x08000000


def _add(kind, **kw):
    tok = secrets.token_urlsafe(12)
    with _lock:
        _streams[tok] = {"kind": kind, "created": time.time(), "size": None, "ctype": None, **kw}
        for k in [k for k, v in _streams.items() if time.time() - v["created"] > 21600]:
            _streams.pop(k, None)
    return tok


def register(url, headers=None, cache=False):
    """cache=True: fetch the whole file over several parallel connections into a temp file
    (YouTube throttles each connection, so songs start instantly and never stall)."""
    return f"http://127.0.0.1:{PORT}/s/{_add('remote', url=url, headers=dict(headers or {}), cache=cache)}"


PIECE = 512 * 1024
WORKERS = 4
CACHE_DIR = os.path.join(os.environ.get("TEMP", "."), "downloader-cache")


class Cache:
    """Sparse temp file filled by parallel workers; readers wait for the pieces they need."""

    def __init__(self, s):
        self.s, self.size = s, s["size"]
        self.n = (self.size + PIECE - 1) // PIECE
        self.done = [False] * self.n
        self.taken = [False] * self.n
        self.want = 0
        self.failed = False
        self.cv = threading.Condition()
        os.makedirs(CACHE_DIR, exist_ok=True)
        self.path = os.path.join(CACHE_DIR, secrets.token_hex(8) + ".part")
        with open(self.path, "wb") as f:
            f.truncate(self.size)
        for _ in range(min(WORKERS, self.n)):
            threading.Thread(target=self._work, daemon=True).start()

    def _next(self):
        with self.cv:
            order = list(range(self.want, self.n)) + list(range(0, self.want))
            for i in order:
                if not self.taken[i]:
                    self.taken[i] = True
                    return i
        return None

    def _work(self):
        up = Upstream(self.s["url"], self.s["headers"])
        fails = 0
        try:
            while not self.failed:
                i = self._next()
                if i is None:
                    return
                a, b = i * PIECE, min(self.size, (i + 1) * PIECE) - 1
                try:
                    r = up.get(a, b)
                    data = r.read()
                    if r.status >= 400 or len(data) != b - a + 1:
                        raise OSError(f"bad piece {r.status}")
                except Exception:
                    up.close()
                    with self.cv:
                        self.taken[i] = False
                    fails += 1
                    if fails > 12:
                        with self.cv:
                            self.failed = True
                            self.cv.notify_all()
                        return
                    time.sleep(0.6)
                    continue
                with open(self.path, "r+b") as f:
                    f.seek(a)
                    f.write(data)
                with self.cv:
                    self.done[i] = True
                    self.cv.notify_all()
        finally:
            up.close()

    def read(self, pos, n):
        i = pos // PIECE
        with self.cv:
            if not self.done[i]:
                self.want = i        # workers jump to where the player is reading (seeks)
            ok = self.cv.wait_for(lambda: self.done[i] or self.failed, timeout=40)
            if not ok or not self.done[i]:
                return b""
        end = min(self.size, (i + 1) * PIECE)
        with open(self.path, "rb") as f:
            f.seek(pos)
            return f.read(min(n, end - pos))


def register_file(path):
    return f"http://127.0.0.1:{PORT}/f/{_add('file', path=path)}"


_thumb_tokens = {}


def thumb_url(path):
    """Frame / cover-art JPEG for a local file: /t/<tok>?t=SECONDS&w=WIDTH (one token per path)."""
    tok = _thumb_tokens.get(path)
    if not tok or tok not in _streams:
        tok = _add("thumb", path=path)
        _streams[tok]["created"] = time.time() + 10 ** 9   # never expire
        _thumb_tokens[path] = tok
    return f"http://127.0.0.1:{PORT}/t/{tok}"


def register_ff(path, video=True, vcopy=True, acopy=True, has_audio=True):
    return f"http://127.0.0.1:{PORT}/x/{_add('ff', path=path, video=video, vcopy=vcopy, acopy=acopy, has_audio=has_audio)}"


def _socks_sock(host, port, timeout):
    import socks
    return socks.create_connection((host, port), timeout=timeout, proxy_type=socks.SOCKS5,
                                   proxy_addr=SOCKS[0], proxy_port=SOCKS[1], proxy_rdns=True)


class _SocksHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = _socks_sock(self.host, self.port or 80, self.timeout)


class _SocksHTTPS(http.client.HTTPSConnection):
    def connect(self):
        self.sock = self._context.wrap_socket(_socks_sock(self.host, self.port or 443, self.timeout), server_hostname=self.host)


class Upstream:
    """Keeps one connection open across chunk requests."""

    def __init__(self, url, headers):
        self.url, self.headers, self.conn, self.key = url, headers, None, None

    def get(self, start, end, redirects=5):
        u = urllib.parse.urlsplit(self.url)
        key = (u.scheme, u.hostname, u.port)
        if self.conn is None or self.key != key:
            self.close()
            cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            if SOCKS:
                cls = _SocksHTTPS if u.scheme == "https" else _SocksHTTP
            self.conn = cls(u.hostname, u.port, timeout=30, **({"context": _ctx} if u.scheme == "https" else {}))
            self.key = key
        h = {k: v for k, v in self.headers.items() if k.lower() not in ("range", "host", "accept-encoding")}
        h["Range"] = f"bytes={start}-{end}" if end is not None else f"bytes={start}-"
        h["Accept-Encoding"] = "identity"
        h["Connection"] = "keep-alive"
        try:
            self.conn.request("GET", u.path + ("?" + u.query if u.query else ""), headers=h)
            r = self.conn.getresponse()
        except (http.client.HTTPException, OSError):
            self.close()
            if redirects <= 0:
                raise
            return self.get(start, end, redirects - 1)
        if r.status in (301, 302, 303, 307, 308) and redirects:
            self.url = urllib.parse.urljoin(self.url, r.getheader("Location"))
            r.read()
            return self.get(start, end, redirects - 1)
        return r

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
        self.conn = None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _range(self, size):
        rng = self.headers.get("Range")
        start, end = 0, (size - 1 if size and size > 0 else None)
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            if a:
                start = int(a)
                if b:
                    end = min(int(b), end) if end is not None else int(b)
            elif b and size:
                start = max(0, size - int(b))
        return bool(rng), start, end

    def _head(self, code, ctype, length=None, crange=None, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes" if length is not None else "none")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        if length is not None:
            self.send_header("Content-Length", str(length))
        if crange:
            self.send_header("Content-Range", crange)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        path, _, query = self.path.partition("?")
        try:
            kind, tok = path.strip("/").split("/", 1)
        except ValueError:
            self.send_error(404)
            return
        s = _streams.get(tok)
        if not s:
            self.send_error(404)
            return
        try:
            if kind == "s":
                self._remote(s)
            elif kind == "f":
                self._file(s)
            elif kind == "x":
                self._ff(s, urllib.parse.parse_qs(query))
            elif kind == "t":
                self._thumb(s, urllib.parse.parse_qs(query))
        except (ConnectionError, socket.timeout, ssl.SSLError, OSError):
            pass  # player closed the connection (seek / pause / quality change)

    # ------------------------------------------------------------ remote
    def _remote(self, s):
        up = Upstream(s["url"], s["headers"])
        try:
            if s["size"] is None:
                # probe with a normal-sized range: YouTube answers 403 to tiny ranges like bytes=0-0
                for attempt in range(8):    # fresh YouTube links answer 403 for the first second or two
                    r = up.get(0, 65535)
                    if r.status < 400:
                        break
                    r.read()
                    up.close()
                    time.sleep(0.7)
                if r.status >= 400:          # expired / rejected link: tell the player so it can refetch
                    self._head(502, "text/plain", 0)
                    return
                cr = r.getheader("Content-Range") or ""
                s["ctype"] = r.getheader("Content-Type") or "application/octet-stream"
                s["size"] = int(cr.split("/")[-1]) if cr.split("/")[-1].isdigit() else int(r.getheader("Content-Length") or 0) or -1
                r.read()
            size = s["size"]
            has_range, start, end = self._range(size)
            if size > 0 and start >= size:
                self._head(416, s["ctype"], 0, f"bytes */{size}")
                return
            length = (end - start + 1) if end is not None else None
            self._head(206 if has_range else 200, s["ctype"], length,
                       f"bytes {start}-{end}/{size}" if has_range and end is not None else None)
            pos = start
            if s.get("cache") and size and size > 0:
                with _lock:
                    if "cobj" not in s or s["cobj"].failed:
                        s["cobj"] = Cache(s)
                c = s["cobj"]
                while pos <= end:
                    buf = c.read(pos, min(262144, end - pos + 1))
                    if not buf:
                        return
                    self.wfile.write(buf)
                    pos += len(buf)
                return
            while end is None or pos <= end:
                stop = pos + CHUNK - 1 if end is None else min(pos + CHUNK - 1, end)
                r = up.get(pos, stop)
                for _ in range(6):
                    if r.status < 400:
                        break
                    r.read()
                    up.close()
                    time.sleep(0.7)
                    r = up.get(pos, stop)
                if r.status >= 400:
                    r.read()
                    break
                got = 0
                while True:
                    buf = r.read(131072)
                    if not buf:
                        break
                    self.wfile.write(buf)
                    got += len(buf)
                if not got:
                    break
                pos += got
        finally:
            up.close()

    # ------------------------------------------------------------ local file
    def _file(self, s):
        p = s["path"]
        size = os.path.getsize(p)
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.lower().endswith((".m4a", ".m4b")):
            ctype = "audio/mp4"
        elif p.lower().endswith(".opus"):
            ctype = "audio/ogg"
        has_range, start, end = self._range(size)
        if start >= size:
            self._head(416, ctype, 0, f"bytes */{size}")
            return
        self._head(206 if has_range else 200, ctype, end - start + 1, f"bytes {start}-{end}/{size}" if has_range else None)
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                buf = f.read(min(262144, left))
                if not buf:
                    break
                self.wfile.write(buf)
                left -= len(buf)

    # ------------------------------------------------------------ thumbnails
    _tcache = {}

    def _thumb(self, s, q):
        t = (q.get("t") or [""])[0]
        w = int((q.get("w") or ["320"])[0] or 320)
        key = (s["path"], t, w)
        data = Handler._tcache.get(key)
        if data is None:
            data = b""
            # first try a frame at t (or ~8% in), then the embedded cover / first frame
            for ss in ([t] if t else ["auto"]) + [None]:
                cmd = [FFMPEG or "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
                if ss == "auto":
                    cmd += ["-ss", "15"]
                elif ss:
                    cmd += ["-ss", str(float(ss))]
                cmd += ["-i", s["path"], "-an", "-frames:v", "1", "-vf", f"scale={w}:-2", "-q:v", "4", "-f", "mjpeg", "pipe:1"]
                try:
                    r = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NO_WINDOW)
                    data = r.stdout if r.returncode == 0 else b""
                except Exception:
                    data = b""
                if data:
                    break
            if len(Handler._tcache) > 400:
                Handler._tcache.clear()
            Handler._tcache[key] = data
        if not data:
            self._head(404, "text/plain", 0)
            return
        self._head(200, "image/jpeg", len(data), extra={"Cache-Control": "max-age=86400"})
        self.wfile.write(data)

    # ------------------------------------------------------------ ffmpeg live convert
    def _ff(self, s, q):
        t = float((q.get("t") or ["0"])[0] or 0)
        cmd = [FFMPEG or "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
        if t > 0:
            cmd += ["-ss", f"{t:.2f}"]
        cmd += ["-i", s["path"]]
        if s["video"]:
            cmd += ["-map", "0:v:0", "-map", "0:a:0?"]
            cmd += ["-c:v", "copy"] if s["vcopy"] else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                                         "-pix_fmt", "yuv420p", "-vf", "scale='min(1920,iw)':-2"]
            cmd += (["-c:a", "copy"] if s["acopy"] else ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]) if s["has_audio"] else []
            cmd += ["-sn", "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]
            ctype = "video/mp4"
        else:
            cmd += ["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "256k", "-ac", "2",
                    "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]
            ctype = "audio/mp4"
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while True:
                buf = p.stdout.read(131072)
                if not buf:
                    break
                self.wfile.write(b"%x\r\n%s\r\n" % (len(buf), buf))
            self.wfile.write(b"0\r\n\r\n")
        finally:
            p.kill()


def start():
    global _server, PORT
    if _server:
        return PORT

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            pass
    import shutil
    shutil.rmtree(CACHE_DIR, ignore_errors=True)   # old song caches from last run
    _server = Server(("127.0.0.1", 0), Handler)
    PORT = _server.server_address[1]
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    return PORT
