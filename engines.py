"""Download engines, bundled tools and blocklists.

yt-dlp handles almost everything (1,800+ sites). When it can't, we fall back to:
  streamlink   live streams (Twitch, Kick, YouTube Live, ...)
  lux          fast Go downloader, strong on Asian sites (Bilibili, Douyin, iQiyi, Youku...)
  gallery-dl   images and videos on social / art sites (X, Reddit, Instagram, Pixiv, Tumblr...)
  you-get      another extractor set (Python)
  direct       sniff the page for .m3u8 / .mpd / .mp4 and pull it with ffmpeg / aria2
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

FROZEN = getattr(sys, "frozen", False)
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
BIN_DIR = os.path.join(BASE_DIR, "bin")
LIST_DIR = os.path.join(BASE_DIR, "assets", "lists")
NO_WINDOW = 0x08000000
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/142.0.0.0 Safari/537.36")


def tool(name):
    """Path to a bundled tool (bin/), falling back to PATH."""
    p = os.path.join(BIN_DIR, name + ".exe")
    return p if os.path.isfile(p) else shutil.which(name)


def js_runtimes():
    """JS runtimes for YouTube's challenge solver. Node/Deno if installed, else bundled QuickJS."""
    rt = {}
    if shutil.which("node"):
        rt["node"] = {}
    if shutil.which("deno"):
        rt["deno"] = {}
    q = tool("qjs")
    if q:
        rt["quickjs"] = {"path": q}
    return rt


def clean(msg):
    return re.sub(r"\x1b\[[0-9;]*m", "", str(msg)).replace("ERROR: ", "").strip()


# --------------------------------------------------------------------------- blocklists
class DomainList:
    """Domain blocklist with parent-domain matching (ads.x.com matches x.com)."""

    def __init__(self, filename, extra=()):
        self.path = os.path.join(LIST_DIR, filename)
        self.extra = set(extra)
        self._set = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._set is None:
                s = set(self.extra)
                try:
                    with open(self.path, encoding="utf-8") as f:
                        for line in f:
                            line = line.strip().lower()
                            if line and not line.startswith("#"):
                                s.add(line.lstrip("*."))
                except OSError:
                    pass
                self._set = s
        return self._set

    def __len__(self):
        return len(self.load())

    def match(self, host):
        s = self.load()
        host = (host or "").lower().strip(".")
        if host.startswith("www."):
            host = host[4:]
        parts = host.split(".")
        for i in range(len(parts) - 1):
            if ".".join(parts[i:]) in s:
                return True
        return False


TRACKERS = DomainList("trackers.txt", extra=(
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "google-analytics.com",
    "googletagmanager.com", "googletagservices.com", "adservice.google.com", "connect.facebook.net",
    "scorecardresearch.com", "quantserve.com", "hotjar.com", "taboola.com", "outbrain.com", "criteo.com",
    "adnxs.com", "amazon-adsystem.com", "moatads.com", "pubmatic.com", "rubiconproject.com", "casalemedia.com",
))
ADULT = DomainList("adult.txt")
ADULT_EXTRACTORS = re.compile(
    r"porn|xhamster|xvideos|xnxx|redtube|youporn|tube8|spankbang|eporner|motherless|xtube|beeg|tnaflix|"
    r"drtuber|sunporno|thisvid|hentai|nuvid|empflix|camsoda|chaturbate|stripchat|bongacams|cam4|myfreecams|"
    r"onlyfans|fansly|manyvids|erome|rule34|nhentai|iwara|xxx|sex|nsfw|adult|lovehome|hellporno|alphaporno|"
    r"txxx|hclips|hdzog|upornia|tubepornclassic|vjav|sextvx|peekvids|playvids|pornez|camwhores|fux|zenporn",
    re.I)


def host_of(url):
    try:
        return urllib.parse.urlsplit(url if "://" in url else "https://" + url).hostname or ""
    except ValueError:
        return ""


def is_adult(url, extractor=""):
    return ADULT.match(host_of(url)) or bool(extractor and ADULT_EXTRACTORS.search(extractor))


# --------------------------------------------------------------------------- versions
def versions():
    out = {}
    try:
        import yt_dlp
        out["yt-dlp"] = yt_dlp.version.__version__
    except Exception:
        out["yt-dlp"] = None
    for mod, name, attr in (("gallery_dl.version", "gallery-dl", "__version__"),
                            ("streamlink", "Streamlink", "__version__"),
                            ("you_get.version", "you-get", "__version__")):
        try:
            m = __import__(mod, fromlist=["x"])
            out[name] = getattr(m, attr, "installed")
        except Exception:
            out[name] = None

    def run(path, args, rx):
        if not path:
            return None
        try:
            r = subprocess.run([path] + args, capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW)
            m = re.search(rx, r.stdout + r.stderr)
            return m.group(1) if m else "installed"
        except Exception:
            return None
    out["FFmpeg"] = run(tool("ffmpeg"), ["-version"], r"ffmpeg version (\S+)")
    out["aria2"] = run(tool("aria2c"), ["--version"], r"aria2 version (\S+)")
    out["lux"] = run(tool("lux"), ["-v"], r"version[: ]+v?([\w.]+)")
    rt = js_runtimes()
    out["JS runtime"] = ", ".join(("QuickJS" if k == "quickjs" else k.capitalize()) for k in rt) or None
    return out


# --------------------------------------------------------------------------- helpers
def run_with_timeout(fn, timeout, *a, **kw):
    box = {}

    def go():
        try:
            box["r"] = fn(*a, **kw)
        except Exception as e:  # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError("timed out")
    if "e" in box:
        raise box["e"]
    return box.get("r")


def http_get(url, headers=None, proxy=None, timeout=20):
    """Fetch a page like a real Chrome (curl_cffi impersonation when available)."""
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"} | (headers or {})
    try:
        from curl_cffi import requests as creq
        r = creq.get(url, headers=h, impersonate="chrome", timeout=timeout,
                     proxies={"http": proxy, "https": proxy} if proxy else None, allow_redirects=True)
        return r.status_code, r.text, str(r.url)
    except Exception:  # noqa: BLE001
        if proxy:
            raise                     # never fall back to a direct connection while a proxy / Tor is on
    # some servers reset Chrome-impersonated TLS: retry as a plain client
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), url


def ffprobe_duration(path):
    p = tool("ffprobe")
    if not p:
        return None
    try:
        r = subprocess.run([p, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        return float(r.stdout.strip())
    except Exception:
        return None


# --------------------------------------------------------------------------- probes
# Every probe returns None (not handled) or a dict:
#   engine, title, uploader, thumb, duration, live, options:[{id,label,sub,size,kind}], extra
def probe_streamlink(url, proxy=None):
    import streamlink
    s = streamlink.Streamlink()
    if proxy:
        s.set_option("http-proxy", proxy)
    try:
        plugin_name, _, _ = s.resolve_url(url)
    except streamlink.exceptions.NoPluginError:
        return None
    streams = s.streams(url)
    if not streams:
        return None
    names = [n for n in streams if n not in ("worst", "best")]
    names.sort(key=lambda n: int(re.match(r"\d+", n).group()) if re.match(r"\d+", n) else -1, reverse=True)
    opts = [{"id": "best", "label": "Best quality", "sub": "Record the live stream", "kind": "video", "auto": True}]
    opts += [{"id": n, "label": n, "sub": "Live stream", "kind": "audio" if "audio" in n else "video"} for n in names]
    return {"engine": "streamlink", "title": f"{plugin_name.capitalize()} live stream", "uploader": plugin_name,
            "live": True, "options": opts}


def probe_lux(url, proxy=None):
    exe = tool("lux")
    if not exe:
        return None
    env = os.environ | ({"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy} if proxy else {})
    r = subprocess.run([exe, "-j", url], capture_output=True, text=True, timeout=45, creationflags=NO_WINDOW,
                       env=env, encoding="utf-8", errors="replace")
    try:
        data = json.loads(r.stdout)
    except ValueError:
        return None
    if isinstance(data, list):
        data = data[0] if data else None
    if not data or not data.get("streams"):
        return None
    opts = []
    for sid, st in sorted(data["streams"].items(), key=lambda kv: kv[1].get("size") or 0, reverse=True):
        opts.append({"id": sid, "label": st.get("quality") or sid, "sub": (st.get("ext") or "").upper(),
                     "size": st.get("size") or 0, "kind": "audio" if "audio" in (st.get("quality") or "") else "video"})
    if opts:
        opts[0]["auto"] = True
    return {"engine": "lux", "title": data.get("title") or "Video", "uploader": data.get("site") or "",
            "options": opts}


def probe_gallery(url, proxy=None):
    from gallery_dl import config, extractor
    from gallery_dl.extractor.message import Message
    config.clear()
    config.set((), "proxy", proxy) if proxy else None
    ex = extractor.find(url)
    if not ex:
        return None
    files, title, uploader = [], "", ""
    for msg in ex:
        if msg[0] == Message.Directory:
            kw = msg[1] if len(msg) > 1 else {}
            title = title or kw.get("title") or kw.get("content") or kw.get("description") or ""
            uploader = uploader or str(kw.get("author", {}).get("name") if isinstance(kw.get("author"), dict)
                                       else kw.get("author") or kw.get("user") or kw.get("uploader") or "")
        elif msg[0] == Message.Url:
            kw = msg[2] if len(msg) > 2 else {}
            files.append({"url": msg[1], "ext": kw.get("extension") or "", "name": kw.get("filename") or ""})
            if len(files) >= 300:
                break
    if not files:
        return None
    vids = [f for f in files if f["ext"].lower() in ("mp4", "webm", "mov", "m4v", "mkv", "gif", "m3u8")]
    imgs = len(files) - len(vids)
    sub = ", ".join(x for x in (f"{len(vids)} video{'s' * (len(vids) != 1)}" if vids else "",
                                f"{imgs} image{'s' * (imgs != 1)}" if imgs else "") if x)
    thumb = next((f["url"] for f in files if f["ext"].lower() in ("jpg", "jpeg", "png", "webp")), "")
    return {"engine": "gallery-dl", "title": (title or ex.category.capitalize() + " post")[:200],
            "uploader": uploader or ex.category, "thumb": thumb,
            "options": [{"id": "all", "label": "Everything in this post", "sub": sub, "kind": "video", "auto": True}]}


_youget_lock = threading.Lock()


def probe_youget(url, proxy=None):
    from you_get import common
    buf = io.StringIO()
    with _youget_lock, contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        try:
            common.any_download(url, json_output=True, info_only=False, output_dir=".", merge=False)
        except BaseException:  # you-get calls sys.exit on errors
            return None
    try:
        data = json.loads(buf.getvalue())
    except ValueError:
        return None
    streams = data.get("streams") or {}
    if not streams:
        return None
    opts = []
    for sid, st in streams.items():
        opts.append({"id": sid, "label": st.get("quality") or st.get("video_profile") or sid,
                     "sub": (st.get("container") or "").upper(), "size": st.get("size") or 0, "kind": "video"})
    opts.sort(key=lambda o: o["size"], reverse=True)
    opts[0]["auto"] = True
    return {"engine": "you-get", "title": data.get("title") or "Video", "uploader": data.get("site") or "",
            "options": opts}


MEDIA_RX = re.compile(r"""(https?:)?//[^\s"'<>\\]+?\.(m3u8|mpd|mp4|webm|m4v|mov)(\?[^\s"'<>\\]*)?""", re.I)


def probe_direct(url, proxy=None):
    """Last resort: look for HLS/DASH manifests or video files in the page itself."""
    path = urllib.parse.urlsplit(url).path.lower()
    if re.search(r"\.(m3u8|mpd|mp4|webm|m4v|mov)$", path):
        found = [url]
        title = os.path.basename(path)
    else:
        status, html, final = http_get(url, proxy=proxy)
        if status >= 400:
            return None
        html_u = html.replace("\\/", "/").replace("\\u002F", "/").replace("&amp;", "&")
        found = []
        for m in re.finditer(r'<meta[^>]+(?:property|name)=["\'](?:og:video(?::secure_url|:url)?|twitter:player:stream)["\'][^>]+content=["\']([^"\']+)', html_u, re.I):
            found.append(m.group(1))
        for m in re.finditer(r'<(?:video|source)[^>]+src=["\']([^"\']+)', html_u, re.I):
            if not m.group(1).startswith(("blob:", "data:")):
                found.append(m.group(1))
        for m in MEDIA_RX.finditer(html_u):
            u = m.group(0)
            found.append(("https:" + u) if u.startswith("//") else u)
        seen, uniq = set(), []
        for u in found:
            u = urllib.parse.urljoin(final, u)
            if u not in seen and not re.search(r"/(ads?|preroll|vast)/", u, re.I):
                seen.add(u)
                uniq.append(u)
        found = uniq[:20]
        t = re.search(r"<title[^>]*>([^<]+)", html, re.I)
        title = t.group(1).strip() if t else host_of(url)
    if not found:
        return None
    rank = lambda u: (".m3u8" in u or ".mpd" in u, "1080" in u, "720" in u)  # noqa: E731
    found.sort(key=rank, reverse=True)
    opts = []
    for i, u in enumerate(found):
        kind = "HLS stream" if ".m3u8" in u.lower() else "DASH stream" if ".mpd" in u.lower() else "Video file"
        opts.append({"id": u, "label": kind, "sub": os.path.basename(urllib.parse.urlsplit(u).path)[:60],
                     "kind": "video", "auto": i == 0})
    return {"engine": "direct", "title": title[:200], "uploader": host_of(url), "options": opts,
            "extra": {"referer": url}}


FALLBACKS = [("streamlink", probe_streamlink, 25), ("lux", probe_lux, 50), ("gallery-dl", probe_gallery, 40),
             ("you-get", probe_youget, 40), ("direct", probe_direct, 25)]


def probe_fallbacks(url, proxy=None, skip=()):
    errors = []
    for name, fn, limit in FALLBACKS:
        if name in skip:
            continue
        try:
            r = run_with_timeout(fn, limit, url, proxy)
            if r:
                return r, errors
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {clean(e)[:160]}")
    return None, errors


# --------------------------------------------------------------------------- downloaders
class Cancelled(Exception):
    pass


def safe_name(s, limit=150):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s or "video").strip(" .")
    return (s[:limit] or "video").strip()


def _ffmpeg_copy(src, dst, headers, job, duration=None):
    """Pull a stream (HLS/DASH/file) with ffmpeg -c copy, reporting progress."""
    exe = tool("ffmpeg")
    if not exe:
        raise RuntimeError("FFmpeg is missing")
    hdr = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-headers", hdr, "-i", src, "-map", "0",
           "-c", "copy", "-bsf:a", "aac_adtstoasc", "-progress", "pipe:1", "-nostats", dst]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=NO_WINDOW)
    t0 = time.time()
    for line in p.stdout:
        if job.cancel.is_set():
            p.kill()
            raise Cancelled()
        k, _, v = line.strip().partition("=")
        if k == "out_time_us" and v.isdigit():
            done = int(v) / 1e6
            if duration:
                job.progress = min(99.0, done * 100 / duration)
            job.eta = ""
            job.speed = f"{done / max(time.time() - t0, 0.1):.1f}x"
        elif k == "total_size" and v.isdigit():
            job.size = f"{int(v) / 1048576:.1f} MB"
    p.wait()
    if p.returncode != 0:
        err = p.stderr.read()[-400:]
        # some streams need the aac filter removed
        if "aac_adtstoasc" in err:
            cmd.remove("-bsf:a"); cmd.remove("aac_adtstoasc")
            p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
            if p.returncode == 0:
                return dst
        raise RuntimeError(clean(err) or "FFmpeg failed")
    return dst


def _aria2(url, folder, name, headers, job, connections=16, proxy=None):
    exe = tool("aria2c")
    if not exe:
        raise RuntimeError("aria2 missing")
    cmd = [exe, "--console-log-level=warn", "--summary-interval=1", "--file-allocation=none", "--continue=true",
           f"-x{connections}", f"-s{connections}", "-k1M", "--auto-file-renaming=false", "--allow-overwrite=true",
           "-d", folder, "-o", name, "--user-agent", headers.get("User-Agent", UA)]
    for k, v in headers.items():
        if k.lower() != "user-agent":
            cmd += ["--header", f"{k}: {v}"]
    if proxy:
        cmd += ["--all-proxy", proxy]
    cmd.append(url)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=NO_WINDOW,
                         encoding="utf-8", errors="replace")
    rx = re.compile(r"\[#\w+\s+([\d.]+\w*i?B)/([\d.]+\w*i?B)\((\d+)%\).*?DL:([\d.]+\w*i?B)(?:\s+ETA:(\w+))?")
    tail = []
    for line in p.stdout:
        if job.cancel.is_set():
            p.kill()
            raise Cancelled()
        m = rx.search(line)
        if m:
            job.status = "downloading"
            job.progress = float(m.group(3))
            job.size = m.group(2).replace("i", "")
            job.speed = m.group(4).replace("i", "") + "/s"
            job.eta = m.group(5) or ""
        else:
            tail.append(line.strip())
    p.wait()
    if p.returncode != 0:
        raise RuntimeError(" ".join(tail[-3:])[:300] or "aria2 failed")
    return os.path.join(folder, name)


def download_direct(job, media_url, folder, title, referer=None, proxy=None, connections=16):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
        o = urllib.parse.urlsplit(referer)
        headers["Origin"] = f"{o.scheme}://{o.netloc}"
    base = safe_name(title)
    low = media_url.lower()
    if ".m3u8" in low or ".mpd" in low:
        job.stage = "Pulling stream with FFmpeg"
        return _ffmpeg_copy(media_url, os.path.join(folder, base + ".mp4"), headers, job)
    ext = os.path.splitext(urllib.parse.urlsplit(media_url).path)[1] or ".mp4"
    try:
        job.stage = "aria2 · multi-connection"
        return _aria2(media_url, folder, base + ext, headers, job, connections, proxy)
    except Cancelled:
        raise
    except Exception:
        job.stage = "FFmpeg"
        return _ffmpeg_copy(media_url, os.path.join(folder, base + ext), headers, job)


def download_streamlink(job, url, stream_name, folder, title, proxy=None):
    import streamlink
    s = streamlink.Streamlink()
    s.set_option("twitch-disable-ads", True)
    if proxy:
        s.set_option("http-proxy", proxy)
    streams = s.streams(url)
    st = streams.get(stream_name) or streams.get("best")
    if not st:
        raise RuntimeError("Stream is offline")
    base = safe_name(title) + time.strftime(" %Y-%m-%d %H-%M")
    ts = os.path.join(folder, base + ".ts")
    job.status, job.stage = "downloading", "Recording live · press stop to finish"
    t0, total = time.time(), 0
    fd = st.open()
    try:
        with open(ts, "wb") as out:
            while not job.cancel.is_set():
                data = fd.read(65536)
                if not data:
                    break
                out.write(data)
                total += len(data)
                el = time.time() - t0
                job.size = f"{total / 1048576:.1f} MB"
                job.speed = f"{total / max(el, 0.1) / 1048576:.1f} MB/s"
                job.eta = time.strftime("%H:%M:%S", time.gmtime(el)) + " recorded"
                job.progress = (el % 60) / 60 * 100
    finally:
        fd.close()
    if not total:
        raise RuntimeError("Nothing was recorded")
    job.status, job.stage = "processing", "Saving as MP4"
    mp4 = os.path.join(folder, base + ".mp4")
    ff = tool("ffmpeg")
    if ff:
        r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", ts, "-c", "copy", mp4],
                           capture_output=True, creationflags=NO_WINDOW)
        if r.returncode == 0:
            os.remove(ts)
            return mp4
    return ts


def download_lux(job, url, stream_id, folder, proxy=None):
    exe = tool("lux")
    env = os.environ | ({"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy} if proxy else {})
    ff = tool("ffmpeg")
    if ff:
        env["PATH"] = os.path.dirname(ff) + os.pathsep + env.get("PATH", "")
    final_dir, folder = folder, _job_tmp(folder, job)
    before = set()
    cmd = [exe, "-o", folder, "-n", "8"] + (["-f", stream_id] if stream_id and stream_id not in ("best", "default") else []) + [url]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW, env=env)
    buf, tail = b"", []
    while True:
        ch = p.stdout.read(256)
        if not ch:
            break
        if job.cancel.is_set():
            p.kill()
            raise Cancelled()
        buf += ch
        text = buf.decode("utf-8", "replace")
        ms = re.findall(r"([\d.]+)%", text)
        if ms:
            job.status, job.progress = "downloading", float(ms[-1])
        sp = re.findall(r"([\d.]+ ?[KMG]i?B/s)", text)
        if sp:
            job.speed = sp[-1].replace("i", "")
        tail = text[-600:].splitlines()
        buf = buf[-2048:]
    p.wait()
    new = [f for f in set(os.listdir(folder)) - before if not f.endswith((".download", ".part"))]
    if p.returncode != 0 or not new:
        shutil.rmtree(folder, ignore_errors=True)
        raise RuntimeError(clean(" ".join(tail[-3:]))[:300] or "lux failed")
    return _collect(folder, final_dir)


def _job_tmp(folder, job):
    tmp = os.path.join(folder, f".tmp-{job.id}")
    os.makedirs(tmp, exist_ok=True)
    return tmp


def _collect(tmp, final_dir):
    """Move finished files from a job's temp folder into the download folder; return the main file."""
    files = [f for f in os.listdir(tmp) if not f.endswith((".download", ".part"))]
    files.sort(key=lambda f: os.path.getsize(os.path.join(tmp, f)), reverse=True)
    main = None
    for f in files:
        dst = os.path.join(final_dir, f)
        base, ext = os.path.splitext(dst)
        n = 1
        while os.path.exists(dst):
            dst = f"{base} ({n}){ext}"
            n += 1
        shutil.move(os.path.join(tmp, f), dst)
        main = main or dst
    shutil.rmtree(tmp, ignore_errors=True)
    return main


def download_gallery(job, url, folder, proxy=None):
    from gallery_dl import config, job as gjob, output
    config.clear()
    config.set((), "base-directory", folder)
    config.set(("extractor",), "directory", ["{category}"])
    if proxy:
        config.set(("extractor",), "proxy", proxy)
    output.initialize_logging(40)
    files = []

    class J(gjob.DownloadJob):
        def handle_url(self, u, kw):
            if job.cancel.is_set():
                raise Cancelled()
            job.status, job.stage = "downloading", f"File {len(files) + 1}"
            super().handle_url(u, kw)
            p = self.pathfmt.realpath if getattr(self, "pathfmt", None) else None
            if p:
                files.append(p)
    j = J(url)
    j.run()
    if not files:
        raise RuntimeError("gallery-dl found nothing to download")
    job.size = f"{len(files)} file{'s' * (len(files) != 1)}"
    return files[0]


def download_youget(job, url, stream_id, folder):
    from you_get import common
    final_dir, folder = folder, _job_tmp(folder, job)
    before = set()
    job.status, job.stage = "downloading", "you-get"
    ff = tool("ffmpeg")
    if ff and os.path.dirname(ff) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = os.path.dirname(ff) + os.pathsep + os.environ.get("PATH", "")
    with _youget_lock, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            common.any_download(url, output_dir=folder, merge=True, info_only=False,
                                **({"stream_id": stream_id} if stream_id and stream_id != "best" else {}))
        except SystemExit:
            pass
    new = [f for f in set(os.listdir(folder)) - before if not f.endswith(".download")]
    if not new:
        shutil.rmtree(folder, ignore_errors=True)
        raise RuntimeError("you-get couldn't download this")
    return _collect(folder, final_dir)
