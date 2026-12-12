"""Downloader: a clean desktop video/audio downloader.

UI: HTML/CSS in ui/, rendered by pywebview (WebView2).
Engines: yt-dlp first, then streamlink / lux / gallery-dl / you-get / direct sniffing (engines.py).
Extras: ad-free player through a local stream proxy, YouTube feed, private tabbed browser (browser.py).
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import winreg
from urllib.parse import quote_plus

import webview
import yt_dlp

import engines as E
import music as M
import streamproxy
import tor as T
import updater as U
from version import __version__

APP_NAME = "Downloader"
DATA_DIR = os.path.join(os.path.expanduser("~"), ".downloader")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
FROZEN = E.FROZEN
BASE_DIR = E.BASE_DIR
UI_DIR = os.path.join(BASE_DIR, "ui")
NO_WINDOW = E.NO_WINDOW

DEFAULTS = {
    "folder": os.path.join(os.path.expanduser("~"), "Downloads", "Downloader"),
    "cookies": "none",
    "max_height": 0,
    "container": "mp4",
    "audio_format": "mp3",
    "concurrent": 3,
    "embed_thumbnail": True,
    "embed_subs": False,
    "embed_chapters": True,
    "clipboard_watch": True,
    "theme": "system",            # system / light / dark
    "sidebar_collapsed": False,
    "block_adult": True,
    "proxy": "",
    "use_aria2": True,
    "connections": 16,
    "browser_trackers": True,
    "browser_fingerprint": True,
    "browser_https_only": True,
    "browser_clear_on_close": True,
    "browser_gpc": True,
    "browser_search": "duckduckgo",
    "player_quality": 1080,
    "local_music": False,
    "save_lyrics": True,          # music downloads: embed lyrics + save a synced .lrc next to the song         # Player: also show songs from the Windows Music folder
    "auto_update": True,
    "tor": False,                 # route everything through Tor (hides your IP)
    "tor_bridges": "",            # "", obfs4, snowflake: for countries that block Tor
    "bookmarks": [],
    "tor_killswitch": True,       # Tor on but not connected: block traffic instead of using your real IP
    "browser_bookmarks_bar": True,
}

URL_RE = re.compile(r"https?://[^\s<>\"']+")
YT_ID_RE = re.compile(r"(?:youtube\.com/(?:watch\?v=|shorts/|embed/|live/)|youtu\.be/)([\w-]{11})")
NO_FALLBACK_RX = re.compile(r"sign in|log ?in|cookies|private|members|DRM|copyright|removed|unavailable in your|"
                            r"timed out|getaddrinfo|Connection|\bblocked\b|\bage[- ]restrict|confirm your age", re.I)


CF_RX = re.compile(r"HTTP Error 403|Cloudflare|impersonat|HTTP Error 429", re.I)
try:  # browser impersonation (curl_cffi) gets past Cloudflare-style bot checks
    from yt_dlp.networking.impersonate import ImpersonateTarget
    IMPERSONATE = ImpersonateTarget.from_str("chrome")
except Exception:  # noqa: BLE001
    IMPERSONATE = None


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def codec_name(c):
    c = (c or "").lower()
    for key, name in (("av01", "AV1"), ("vp09", "VP9"), ("vp9", "VP9"), ("avc", "H.264"), ("h264", "H.264"),
                      ("hev", "HEVC"), ("hvc", "HEVC"), ("h265", "HEVC"), ("opus", "Opus"), ("mp4a", "AAC"),
                      ("aac", "AAC"), ("mp3", "MP3"), ("vorbis", "Vorbis"), ("flac", "FLAC"), ("ac-3", "AC-3"),
                      ("ec-3", "E-AC-3")):
        if c.startswith(key):
            return name
    return c.split(".")[0].upper() if c and c != "none" else ""


def fsize(f, duration=None):
    s = f.get("filesize") or f.get("filesize_approx")
    if not s and duration and f.get("tbr"):
        s = f["tbr"] * 1000 / 8 * duration
    return int(s) if s else 0


def best_thumb(info):
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    if thumbs:
        thumbs.sort(key=lambda t: (t.get("width") or 0) * (t.get("height") or 0) or t.get("preference") or 0)
        return thumbs[-1]["url"]
    m = YT_ID_RE.search(info.get("url") or info.get("webpage_url") or "")
    vid = m.group(1) if m else (info.get("id") if info.get("ie_key") == "Youtube" else None)
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""


def read_clipboard():
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(13)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def system_dark():
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


class Job:
    FIELDS = ("id", "title", "thumb", "uploader", "kind", "label", "status", "progress", "speed", "eta", "size",
              "stage", "error", "filepath", "created", "engine")

    def __init__(self, payload):
        self.id = uuid.uuid4().hex[:10]
        self.payload = payload
        self.title = payload.get("title") or payload["url"]
        self.thumb = payload.get("thumb") or ""
        self.uploader = payload.get("uploader") or ""
        self.kind = payload.get("kind", "video")
        self.label = payload.get("label") or ""
        self.engine = payload.get("engine") or "yt-dlp"
        self.status = "queued"
        self.progress = 0.0
        self.speed = self.eta = self.size = self.stage = self.error = self.filepath = ""
        self.created = time.time()
        self.cancel = threading.Event()

    def to_dict(self):
        return {k: getattr(self, k) for k in self.FIELDS} | {"url": self.payload["url"]}


class Api:
    """Everything exposed to the UI as window.pywebview.api.*"""

    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.data_dir = DATA_DIR
        self._settings = DEFAULTS | load_json(SETTINGS_FILE, {})
        self._history = load_json(HISTORY_FILE, [])
        self._jobs, self._order = {}, []
        self._lock = threading.Lock()
        self._slots = threading.Semaphore(max(1, int(self._settings["concurrent"])))
        self._window = None
        self._feed_cache = {}
        self._last_clip = ""
        self._versions = None
        threading.Thread(target=lambda: (E.TRACKERS.load(), E.ADULT.load()), daemon=True).start()

    # ------------------------------------------------------------------ window
    def _hwnd(self):
        return self._window.native.Handle.ToInt32()

    def _on_ui(self, fn):
        from System import Func, Type
        result = {}

        def wrap():
            result["r"] = fn()
            return None
        self._window.native.Invoke(Func[Type](wrap))
        return result.get("r")

    def win_drag(self, edge="caption"):
        ht = {"caption": 2, "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
              "bottom": 15, "bottomleft": 16, "bottomright": 17}.get(edge, 2)
        hwnd = self._hwnd()

        def go():
            ctypes.windll.user32.ReleaseCapture()
            ctypes.windll.user32.SendMessageW(hwnd, 0xA1, ht, 0)
        self._on_ui(go)

    def win_minimize(self):
        self._window.minimize()

    def win_toggle_max(self):
        form = self._window.native

        def go():
            from System.Windows.Forms import FormWindowState, Screen
            if form.WindowState == FormWindowState.Maximized:
                form.WindowState = FormWindowState.Normal
                return False
            form.MaximizedBounds = Screen.FromHandle(form.Handle).WorkingArea
            form.WindowState = FormWindowState.Maximized
            return True
        return self._on_ui(go)

    def win_fullscreen(self, on):
        """Real full screen: cover the whole monitor including the taskbar."""
        form = self._window.native

        def go():
            from System.Windows.Forms import FormWindowState, Screen
            scr = Screen.FromHandle(form.Handle)
            if on:
                if not getattr(self, "_fs_prev", None):
                    self._fs_prev = form.WindowState
                form.WindowState = FormWindowState.Normal
                form.MaximizedBounds = scr.Bounds
                form.WindowState = FormWindowState.Maximized
            else:
                prev = getattr(self, "_fs_prev", None)
                self._fs_prev = None
                form.MaximizedBounds = scr.WorkingArea
                form.WindowState = FormWindowState.Normal
                if prev == FormWindowState.Maximized:
                    form.WindowState = FormWindowState.Maximized
        self._on_ui(go)

    def win_is_max(self):
        from System.Windows.Forms import FormWindowState
        return self._window.native.WindowState == FormWindowState.Maximized

    def win_close(self):
        threading.Thread(target=self._window.destroy, daemon=True).start()

    def _style_window(self):
        try:
            pref = ctypes.c_int(2)  # rounded corners on Windows 11
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self._hwnd(), 33, ctypes.byref(pref), 4)
        except Exception:
            pass

    def _ui_base(self):
        u = self._window.real_url or ""
        return u.rsplit("/", 1)[0] + "/"

    def _js(self, code):
        try:
            self._window.evaluate_js(code)
        except Exception:
            pass

    def _notify(self, msg, kind="info"):
        self._js(f"window.app && app.toast({json.dumps(msg)}, {json.dumps(kind)})")

    def _focus_main(self):
        try:
            self._window.restore()
            self._on_ui(lambda: self._window.native.Activate())
        except Exception:
            pass

    def _receive_link(self, url):
        self._js(f"window.app && app.receiveLink({json.dumps(url)})")
        self._focus_main()

    def _is_dark(self):
        t = self._settings.get("theme", "system")
        return system_dark() if t == "system" else t == "dark"

    # ---------------------------------------------------------------- settings
    def get_settings(self):
        return self._settings | {"frozen": FROZEN, "yt_dlp_version": yt_dlp.version.__version__, "version": __version__,
                                 "ffmpeg": bool(E.tool("ffmpeg")), "system_dark": system_dark(),
                                 "data_dir": DATA_DIR}

    def set_settings(self, values):
        allowed = {k: v for k, v in values.items() if k in DEFAULTS}
        self._settings.update(allowed)
        if "cookies" in allowed:
            self._cookie_state.pop(allowed["cookies"], None)
        save_json(SETTINGS_FILE, self._settings)
        if "concurrent" in allowed:
            self._slots = threading.Semaphore(max(1, int(self._settings["concurrent"])))
        if "theme" in allowed:
            self._apply_theme_to_browsers()
        return self.get_settings()

    def _apply_theme_to_browsers(self):
        import browser
        dark = self._is_dark()
        for b in list(browser.BrowserWindow.instances):
            try:
                self._on_ui(lambda b=b: b.set_theme(dark))
            except Exception:
                pass

    # ---------------------------------------------------------------- tor (free IP hiding)
    def _tor_ready(self):
        self._net_guard()
        self._feed_cache.clear()
        self._reset_embedded()
        self._notify("Tor is on. Your IP is hidden for downloads, music, the feed and the browser.", "ok")

    def tor_set(self, on):
        self.set_settings({"tor": bool(on)})
        self._reset_embedded()
        if on:
            br = self._settings.get("tor_bridges") or None
            T.start(br if br in ("obfs4", "snowflake", "meek") else None, on_ready=self._tor_ready)
        else:
            T.stop()
        self._net_guard()
        self._feed_cache.clear()
        # the main window's pictures follow the Tor setting it was started with
        return self.tor_status() | {"restart": bool(on) != self._ui_tor}

    def tor_status(self):
        return {k: T.state.get(k) for k in ("status", "progress", "summary", "ip", "is_tor", "error", "method")} | \
               {"available": bool(T.exe()), "killswitch": self._killswitch(), "ui_tor": self._ui_tor}

    # ---------------------------------------------------------------- security
    _ui_tor = False

    def restart(self):
        """Start a fresh copy of the app, then close this one."""
        args = [sys.executable] if FROZEN else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(args, cwd=os.path.dirname(args[-1]), creationflags=0x00000008)
        self.win_close()

    def wipe(self):
        """Remove traces: download history, play history, sign-ins, browser data, caches."""
        import shutil
        self._history = []
        save_json(HISTORY_FILE, [])
        try:
            d = M._lib(); d["history"] = []; M._lib_save(d)
        except Exception:  # noqa: BLE001
            pass
        for p in (os.path.join(DATA_DIR, "cookies.txt"),):
            try:
                os.remove(p)
            except OSError:
                pass
        for sub in ("browser", "browser-ui"):
            shutil.rmtree(os.path.join(DATA_DIR, sub), ignore_errors=True)
        shutil.rmtree(streamproxy.CACHE_DIR, ignore_errors=True)
        self._feed_cache.clear()
        M._cache.clear()
        if self._settings.get("cookies") == "app":
            self.set_settings({"cookies": "none"})
        return True

    def _guard_main_window(self):
        """The main window holds the app's controls: never let it load an outside page."""
        if getattr(self, "_guarded", False):
            return
        self._guarded = True
        base = self._ui_base()

        def attach():
            core = self._window.native.webview.CoreWebView2

            def nav(sender, e):
                uri = e.Uri or ""
                if uri.startswith(base) or uri.startswith(("about:", "data:")):
                    return
                e.Cancel = True
                if uri.startswith(("http://", "https://")):
                    threading.Thread(target=lambda: self.open_browser(uri), daemon=True).start()

            def new_win(sender, e):
                e.Handled = True
                uri = e.Uri or ""
                if uri.startswith(("http://", "https://")):
                    threading.Thread(target=lambda: self.open_browser(uri), daemon=True).start()
            core.NavigationStarting += nav
            core.NewWindowRequested += new_win
            core.Settings.AreDevToolsEnabled = not FROZEN
            core.Settings.IsPasswordAutosaveEnabled = False
            core.Settings.IsGeneralAutofillEnabled = False
        try:
            self._on_ui(attach)
        except Exception:  # noqa: BLE001
            self._guarded = False

    def tor_new_identity(self):
        return T.new_identity()

    def tor_real_ip(self):
        return T.real_ip() if T.state["status"] != "on" else None

    # ---------------------------------------------------------------- updates
    def update_check(self):
        U.PROXY = self._proxy()
        if U.PROXY == self.DEAD:
            return {"ok": False, "error": "Tor is still connecting", "current": __version__}
        return U.check()

    def update_install(self):
        U.PROXY = self._proxy()
        return U.start_install()

    def update_state(self):
        return {k: v for k, v in U.state.items() if k != "bat"}

    def update_apply(self):
        return U.apply_and_restart(lambda: threading.Thread(target=self._window.destroy, daemon=True).start())

    def engines_info(self):
        if self._versions is None:
            self._versions = E.versions()
        return {"versions": self._versions, "trackers": len(E.TRACKERS), "adult": len(E.ADULT)}

    def supported_sites(self):
        """Every site yt-dlp has an extractor for (adult ones hidden when blocking is on)."""
        names = set()
        for ie in yt_dlp.extractor.gen_extractor_classes():
            n = (getattr(ie, "IE_NAME", "") or ie.__name__.replace("IE", "")).split(":")[0]
            if not n or n.lower() in ("generic", "youtube-dl"):
                continue
            if self._settings.get("block_adult") and E.ADULT_EXTRACTORS.search(n):
                continue
            names.add(n)
        return sorted(names, key=str.lower)

    def pick_folder(self):
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._settings["folder"])
        if r:
            self.set_settings({"folder": r[0]})
            return r[0]
        return None

    def import_links(self):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                            file_types=("Text files (*.txt;*.csv;*.m3u)", "All files (*.*)"))
        if not r:
            return []
        try:
            with open(r[0], encoding="utf-8", errors="replace") as f:
                return list(dict.fromkeys(URL_RE.findall(f.read())))[:1000]
        except OSError:
            return []

    def open_folder(self, path=None):
        path = path or self._settings["folder"]
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    def open_url(self, url):
        if re.match(r"https?://", url or ""):
            os.startfile(url)

    def clipboard(self):
        if not self._settings.get("clipboard_watch"):
            return None
        try:
            text = read_clipboard()
        except Exception:
            return None
        m = URL_RE.search(text or "")
        if not m or m.group(0) == self._last_clip:
            return None
        self._last_clip = m.group(0)
        return m.group(0)

    def read_clipboard(self):
        try:
            m = URL_RE.search(read_clipboard() or "")
            return m.group(0) if m else ""
        except Exception:
            return ""

    def update_engine(self):
        if FROZEN:
            return {"ok": False, "msg": "This build has its engines built in. Run build.bat in the project "
                                        "folder to rebuild with the newest yt-dlp."}
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]", "gallery-dl",
                            "streamlink"], capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            return {"ok": False, "msg": r.stderr[-400:]}
        self._versions = None
        return {"ok": True, "msg": "Engines updated. Restart the app to use the new versions."}

    def _opts(self, **extra):
        o = dict(quiet=True, no_warnings=True, noprogress=True, windowsfilenames=True,
                 js_runtimes=E.js_runtimes(), remote_components=["ejs:github"])
        ff = E.tool("ffmpeg")
        if ff:
            o["ffmpeg_location"] = os.path.dirname(ff)
        br = self._settings.get("cookies", "none")
        cf = os.path.join(DATA_DIR, "cookies.txt")
        if br == "app":
            if os.path.exists(cf):
                o["cookiefile"] = cf
        elif br != "none" and self._cookies_ok(br):
            o["cookiesfrombrowser"] = (br,)
        elif br != "none" and os.path.exists(cf):
            o["cookiefile"] = cf                      # browser locked: fall back to the in-app login
        if self._proxy():
            o["proxy"] = self._proxy()
        o.update(extra)
        return o

    _cookie_state = {}
    _cookie_lock = threading.Lock()
    _cookie_warned = set()

    def _cookies_ok(self, browser):
        """Chrome/Edge lock their cookie database while open (app-bound encryption). Test once, and if the
        browser's cookies can't be read, carry on without them instead of failing every request."""
        with self._cookie_lock:
            return self._cookies_check(browser)

    def _cookies_check(self, browser):
        st = self._cookie_state.get(browser)
        if st is None or (not st[0] and time.time() - st[1] > 600):
            try:
                from yt_dlp.cookies import extract_cookies_from_browser
                class _Quiet:
                    def debug(self, m): pass
                    def info(self, m): pass
                    def warning(self, m, only_once=False): pass
                    def error(self, m): pass
                    def progress_bar(self):
                        return None
                extract_cookies_from_browser(browser, logger=_Quiet())
                st = (True, time.time())
            except Exception as e:  # noqa: BLE001
                st = (False, time.time())
                if browser not in self._cookie_warned:
                    self._cookie_warned.add(browser)
                    self._notify(f"{browser.capitalize()} locks its saved logins, so they can't be read. Use Settings ? Accounts ? "
                                 "Sign in instead: you sign in once inside Downloader.", "info")
            self._cookie_state[browser] = st
        return st[0]

    def _cookie_failed(self, msg):
        """True (and cookies switched off for this browser) if an error came from reading browser cookies."""
        br = self._settings.get("cookies", "none")
        if br == "none" or not re.search(r"cookie (database|file)|cookies from|decrypt", msg or "", re.I):
            return False
        if self._cookie_state.get(br, (True,))[0] is False:
            return False
        self._cookie_state[br] = (False, time.time())
        return True

    DEAD = "socks5h://127.0.0.1:9"   # nothing listens here: requests fail instead of leaking

    def _killswitch(self):
        return bool(self._settings.get("tor")) and self._settings.get("tor_killswitch", True) and not T.proxy_url()

    def _proxy(self):
        """Tor when it is on, the kill switch while Tor is still connecting, else the user's proxy, else direct."""
        if T.proxy_url():
            return T.proxy_url()
        if self._killswitch():
            return self.DEAD
        return self._settings.get("proxy") or None

    def _net_guard(self):
        """Point every network path (stream server, YouTube Music, lyrics) at Tor / the kill switch."""
        if T.proxy_url():
            streamproxy.SOCKS = ("127.0.0.1", T.state["port"])
        elif self._killswitch():
            streamproxy.SOCKS = ("127.0.0.1", 9)
        else:
            streamproxy.SOCKS = None
        M.set_proxy(None if self._proxy() is None else self._proxy())

    def _blocked(self, url, extractor=""):
        return bool(self._settings.get("block_adult")) and E.is_adult(url, extractor)

    BLOCK_MSG = "Adult sites are blocked. You can change this in Settings › Safety."

    # ----------------------------------------------------------------- analyse
    def analyze(self, url):
        url = (url or "").strip()
        if not url:
            return {"ok": False, "error": "Paste a link first."}
        if not re.match(r"https?://", url):
            url = "https://" + url
        if self._blocked(url):
            return {"ok": False, "error": self.BLOCK_MSG, "blocked": True}
        if M.is_spotify(url):
            r = self._safe(M.spotify, url)
            if not r["ok"]:
                return {"ok": False, "error": "Couldn't read that Spotify link: " + r["error"]}
            return {"ok": True, "type": "spotify", "url": url, **r["data"]}
        errors = []

        class Log:
            def debug(self, m): pass
            def info(self, m): pass
            def warning(self, m): pass
            def error(self, m): errors.append(E.clean(m))

        info, err = None, None
        for attempt in (0, 1):
            extra = {"impersonate": IMPERSONATE} if attempt and IMPERSONATE else {}
            try:
                with yt_dlp.YoutubeDL(self._opts(extract_flat="in_playlist", logger=Log(), socket_timeout=20,
                                                 **extra)) as ydl:
                    info = ydl.extract_info(url, download=False)
                err = None
                break
            except Exception as e:  # noqa: BLE001
                err = errors[-1] if errors else E.clean(e)
                if attempt or not CF_RX.search(err or ""):
                    break
        if not info and T.proxy_url() and re.search(r"not a bot|Sign in to confirm|HTTP Error 429|403", err or ""):
            for _ in range(3):              # this Tor exit is blocked: switch exit server and retry
                errors.clear()
                T.new_identity()
                try:
                    with yt_dlp.YoutubeDL(self._opts(extract_flat="in_playlist", logger=Log(), socket_timeout=25)) as ydl:
                        info = ydl.extract_info(url, download=False)
                    err = None
                    break
                except Exception as e:  # noqa: BLE001
                    err = errors[-1] if errors else E.clean(e)
        if info and self._blocked(url, info.get("extractor_key") or ""):
            return {"ok": False, "error": self.BLOCK_MSG, "blocked": True}

        if not info:
            if err and NO_FALLBACK_RX.search(err) and "Unsupported URL" not in err:
                return {"ok": False, "error": err}
            r, fb_errors = E.probe_fallbacks(url, self._proxy())
            if r:
                return {"ok": True, "type": "generic", "url": url, **r}
            return {"ok": False, "error": err or "Nothing found at that link.",
                    "tried": ["yt-dlp"] + [e.split(":")[0] for e in fb_errors] + ["streamlink", "lux", "gallery-dl",
                                                                                   "you-get", "direct"]}

        if info.get("_type") in ("playlist", "multi_video") or info.get("entries") is not None:
            entries = []
            for e in list(info.get("entries") or [])[:500]:
                if not e:
                    continue
                entries.append({"url": e.get("url") or e.get("webpage_url") or "",
                                "title": e.get("title") or e.get("id") or "Untitled", "duration": e.get("duration"),
                                "thumb": best_thumb(e), "uploader": e.get("channel") or e.get("uploader") or ""})
            return {"ok": True, "type": "playlist", "title": info.get("title") or "Playlist",
                    "uploader": info.get("channel") or info.get("uploader") or "",
                    "thumb": best_thumb(info) or (entries[0]["thumb"] if entries else ""),
                    "url": info.get("webpage_url") or url, "extractor": info.get("extractor_key") or "",
                    "entries": entries}
        return {"ok": True, "type": "video", "engine": "yt-dlp", **self._describe(info, url)}

    def _describe(self, info, url):
        dur = info.get("duration")
        formats = info.get("formats") or [info]
        audio_only = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
        normal_audio = [f for f in audio_only if "drc" not in (f.get("format_id") or "")] or audio_only
        normal_audio.sort(key=lambda f: (f.get("abr") or f.get("tbr") or 0, fsize(f, dur)))
        best_audio = normal_audio[-1] if normal_audio else None
        best_audio_size = fsize(best_audio, dur) if best_audio else 0

        groups = {}
        for f in formats:
            if f.get("vcodec") in (None, "none") or not f.get("height"):
                continue
            if (f.get("protocol") or "").startswith("mhtml"):
                continue
            fps = round(f.get("fps") or 30)
            hdr = (f.get("dynamic_range") or "SDR") != "SDR"
            key = (f["height"], fps > 30, hdr)
            score = (f.get("tbr") or 0, fsize(f, dur))
            if key not in groups or score > groups[key][0]:
                groups[key] = (score, f)
        video = []
        for (h, _, hdr), (_, f) in sorted(groups.items(), key=lambda kv: kv[0], reverse=True):
            has_audio = f.get("acodec") not in (None, "none")
            fps = round(f.get("fps") or 0)
            video.append({"id": f["format_id"], "height": h, "width": f.get("width"), "fps": fps,
                          "label": f"{h}p" + (str(fps) if fps > 30 else ""), "quality": self._quality_name(h),
                          "codec": codec_name(f.get("vcodec")), "hdr": hdr, "has_audio": has_audio,
                          "ext": f.get("ext"), "size": fsize(f, dur) + (0 if has_audio else best_audio_size)})
        audio = []
        for f in sorted(normal_audio, key=lambda f: f.get("abr") or f.get("tbr") or 0, reverse=True):
            abr = round(f.get("abr") or f.get("tbr") or 0)
            cn = codec_name(f.get("acodec"))
            audio.append({"id": f["format_id"], "codec": cn, "abr": abr, "ext": f.get("ext"), "size": fsize(f, dur),
                          "label": f"{cn} · {abr} kbps" if abr else cn, "lang": f.get("language") or ""})
        return {
            "url": info.get("webpage_url") or url, "id": info.get("id"),
            "title": info.get("title") or "Untitled", "uploader": info.get("channel") or info.get("uploader") or "",
            "duration": dur, "views": info.get("view_count"), "likes": info.get("like_count"),
            "date": info.get("upload_date") or "", "thumb": best_thumb(info),
            "extractor": info.get("extractor_key") or info.get("extractor") or "",
            "description": (info.get("description") or "")[:600],
            "video": video, "audio": audio, "best_audio_size": best_audio_size,
            "subtitles": sorted((info.get("subtitles") or {}).keys())[:40],
            "preview": self._player_sources(info), "live": bool(info.get("is_live")),
        }

    @staticmethod
    def _quality_name(h):
        return ("8K" if h >= 4320 else "4K" if h >= 2160 else "2K" if h >= 1440 else "Full HD" if h >= 1080
                else "HD" if h >= 720 else "SD")

    # ----------------------------------------------------------------- player
    def _player_sources(self, info, cache_audio=False):
        """Ad-free playback: pick browser-playable streams and route them through the local proxy."""
        fmts = [f for f in (info.get("formats") or []) if f.get("url")
                and (f.get("protocol") or "") in ("https", "http")]
        if not fmts and info.get("url") and (info.get("protocol") or "") in ("https", "http"):
            fmts = [info]
        reg = lambda f: streamproxy.register(f["url"], f.get("http_headers") or {"User-Agent": E.UA})  # noqa: E731
        ok_v = lambda f: (f.get("vcodec") or "").startswith(("avc1", "vp09", "vp9", "av01", "h264")) \
            or (f.get("ext") in ("mp4", "webm") and f.get("vcodec") not in (None, "none"))  # noqa: E731
        audio = [f for f in fmts if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")
                 and "drc" not in (f.get("format_id") or "") and f.get("ext") in ("m4a", "webm", "mp4", "mp3")]
        audio.sort(key=lambda f: (f.get("ext") == "m4a", f.get("abr") or f.get("tbr") or 0))
        best_a = self._working_audio(info) if audio else None
        best_a = best_a or (audio[-1] if audio else None)
        a_url = (streamproxy.register(best_a["url"], best_a.get("http_headers") or {"User-Agent": E.UA}, cache=True)
                 if cache_audio else reg(best_a)) if best_a else None
        out = {"qualities": [], "audio": a_url}
        if a_url:
            out["audio_only"] = a_url
        prog = [f for f in fmts if f.get("vcodec") not in (None, "none") and f.get("acodec") not in (None, "none")
                and f.get("ext") in ("mp4", "webm", "m4v", "mov")]
        prog.sort(key=lambda f: f.get("height") or 0)
        by_h = {}
        if a_url:
            for f in fmts:
                if f.get("acodec") == "none" and f.get("height") and ok_v(f):
                    h = f["height"]
                    # prefer H.264, then VP9, then AV1 (AV1 decode can be heavy)
                    rank = 3 if (f.get("vcodec") or "").startswith("avc1") else 2 if "vp" in (f.get("vcodec") or "") else 1
                    cur = by_h.get(h)
                    if not cur or (rank, f.get("tbr") or 0) > cur[0]:
                        by_h[h] = ((rank, f.get("tbr") or 0), f)
        for h in sorted(by_h, reverse=True):
            f = by_h[h][1]
            out["qualities"].append({"label": f"{h}p" + (str(round(f['fps'])) if (f.get('fps') or 0) > 30 else ""),
                                     "height": h, "video": reg(f), "audio": a_url, "sync": True})
        if prog:
            f = prog[-1]
            h = f.get("height") or 0
            if not any(q["height"] == h for q in out["qualities"]):
                out["qualities"].append({"label": f"{h}p" if h else "Default", "height": h, "video": reg(f),
                                         "sync": False})
            out["qualities"].sort(key=lambda q: q["height"], reverse=True)
        return out

    def watch(self, url):
        """Data for the in-app ad-free player page."""
        if self._blocked(url):
            return {"ok": False, "error": self.BLOCK_MSG}
        try:
            with yt_dlp.YoutubeDL(self._opts(noplaylist=True, socket_timeout=20)) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": E.clean(e)}
        if info.get("entries"):
            info = next((e for e in info["entries"] if e), info)
        src = self._player_sources(info)
        chans = info.get("channel_url") or info.get("uploader_url") or ""
        return {"ok": True, "url": info.get("webpage_url") or url, "title": info.get("title") or "Untitled",
                "uploader": info.get("channel") or info.get("uploader") or "", "channel_url": chans,
                "followers": info.get("channel_follower_count"), "views": info.get("view_count"),
                "likes": info.get("like_count"), "date": info.get("upload_date") or "",
                "duration": info.get("duration"), "thumb": best_thumb(info),
                "description": (info.get("description") or "")[:4000], "live": bool(info.get("is_live")),
                "chapters": [{"t": c.get("start_time"), "title": c.get("title")} for c in (info.get("chapters") or [])][:60],
                "sources": src, "extractor": info.get("extractor_key") or ""}

    def channel(self, url, count=12):
        if not url:
            return {"ok": False, "items": []}
        key = ("chan", url)
        hit = self._feed_cache.get(key)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        target = url.rstrip("/") + ("/videos" if "youtube.com" in url and not url.rstrip("/").endswith("/videos") else "")
        info = None
        for t in dict.fromkeys((target, url)):
            try:
                with yt_dlp.YoutubeDL(self._opts(extract_flat=True, playlistend=count)) as ydl:
                    info = ydl.extract_info(t, download=False)
                break
            except Exception:  # noqa: BLE001
                continue
        if not info:
            return {"ok": False, "items": []}
        items = self._flat_items(info, "youtube")
        if not items:  # channel home page: entries are shelves, flatten one level
            for e in info.get("entries") or []:
                items += self._flat_items(e, "youtube") if isinstance(e, dict) and e.get("entries") else []
        res = {"ok": True, "items": items[:count]}
        self._feed_cache[key] = (time.time(), res)
        return res

    # ---------------------------------------------------------------- download
    def download(self, payload):
        if self._blocked(payload.get("url", "")):
            self._notify(self.BLOCK_MSG, "err")
            return None
        job = Job(payload)
        with self._lock:
            self._jobs[job.id] = job
            self._order.append(job.id)
        threading.Thread(target=self._run_job, args=(job,), daemon=True).start()
        return job.id

    def download_many(self, items):
        return [self.download(p) for p in items]

    def jobs(self):
        with self._lock:
            live = [self._jobs[i].to_dict() for i in reversed(self._order)]
        ids = {j["id"] for j in live}
        hist = [h for h in self._history if h.get("id") not in ids][:300]
        for j in live + hist:   # no thumbnail from the site: use a frame / cover from the file itself
            if not j.get("thumb") and j.get("status") == "done" and j.get("filepath") and os.path.exists(j["filepath"]):
                j["thumb"] = streamproxy.thumb_url(j["filepath"])
        return {"jobs": live, "history": hist}

    def cancel(self, job_id):
        j = self._jobs.get(job_id)
        if j and j.status in ("queued", "downloading", "processing"):
            j.cancel.set()
            if j.status == "queued":
                j.status = "cancelled"

    def cancel_all(self):
        for i in list(self._jobs):
            self.cancel(i)

    def retry(self, job_id):
        j = self._jobs.get(job_id)
        if j:
            self.remove(job_id)
            return self.download(j.payload)
        h = next((h for h in self._history if h.get("id") == job_id), None)
        if h and h.get("payload"):
            return self.download(h["payload"])
        return None

    def retry_failed(self):
        ids = [i for i, j in list(self._jobs.items()) if j.status in ("error", "cancelled")]
        return [self.retry(i) for i in ids]

    def remove(self, job_id):
        with self._lock:
            j = self._jobs.pop(job_id, None)
            if job_id in self._order:
                self._order.remove(job_id)
        if j:
            j.cancel.set()
        before = len(self._history)
        self._history = [h for h in self._history if h.get("id") != job_id]
        if len(self._history) != before:
            save_json(HISTORY_FILE, self._history)

    def clear_finished(self):
        with self._lock:
            for i in [i for i in self._order if self._jobs[i].status in ("done", "error", "cancelled")]:
                self._order.remove(i)
                self._jobs.pop(i)
        self._history = []
        save_json(HISTORY_FILE, self._history)

    def open_file(self, path):
        if path and os.path.exists(path):
            os.startfile(path)
            return True
        return False

    def show_in_folder(self, path):
        if path and os.path.exists(path):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
            return True
        self.open_folder()
        return False

    def _ytdlp_opts(self, job):
        p, s = job.payload, self._settings
        folder = s["folder"]

        def hook(d):
            if job.cancel.is_set():
                raise E.Cancelled()
            if d["status"] == "downloading":
                job.status = "downloading"
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    job.progress = min(100.0, d.get("downloaded_bytes", 0) * 100 / total)
                    job.size = f"{total / 1048576:.1f} MB"
                job.speed = (d.get("_speed_str") or "").strip()
                job.eta = (d.get("_eta_str") or "").strip()
                info = d.get("info_dict") or {}
                v, a = info.get("vcodec"), info.get("acodec")
                job.stage = ("Video stream" if v not in (None, "none") and a in (None, "none") else
                             "Audio stream" if v in (None, "none") and a not in (None, "none") else "")
            elif d["status"] == "finished":
                job.progress = 100.0

        def pp_hook(d):
            if job.cancel.is_set():
                raise E.Cancelled()
            if d["status"] == "started":
                job.status = "processing"
                job.stage = {"Merger": "Merging video + audio", "FFmpegExtractAudio": "Converting audio",
                             "EmbedThumbnail": "Adding cover art", "FFmpegMetadata": "Writing tags",
                             "FFmpegEmbedSubtitle": "Adding subtitles",
                             "FFmpegVideoRemuxer": "Remuxing"}.get(d.get("postprocessor"), "Finishing")

        o = self._opts(outtmpl=os.path.join(folder, "%(title).180B.%(ext)s"),
                       progress_hooks=[hook], postprocessor_hooks=[pp_hook],
                       concurrent_fragment_downloads=8, retries=10, fragment_retries=10,
                       noplaylist=True, overwrites=False, continuedl=True, live_from_start=False)
        # aria2: many connections per file. YouTube throttles parallel ranges, so it keeps the native downloader.
        aria = E.tool("aria2c")
        if s.get("use_aria2") and aria and "youtu" not in p["url"] and not (self._proxy() or "").startswith("socks"):
            n = int(s.get("connections") or 16)
            o["external_downloader"] = {"http": aria}
            o["external_downloader_args"] = {"aria2c": [f"-x{n}", f"-s{n}", "-k1M", "--file-allocation=none",
                                                        "--summary-interval=1"]}
        pps = []
        if job.kind == "audio":
            o["format"] = f"{p['afmt']}/ba/b" if p.get("afmt") else "ba[format_id!*=drc]/ba/b"
            fmt = p.get("audio_format") or s["audio_format"]
            pps.append({"key": "FFmpegExtractAudio", "preferredcodec": "best" if fmt == "original" else fmt,
                        "preferredquality": "0"})
            o["writethumbnail"] = s["embed_thumbnail"] and fmt in ("mp3", "m4a", "flac", "opus", "original")
        else:
            container = p.get("container") or s["container"]
            if p.get("vfmt"):
                o["format"] = p["vfmt"] if p.get("vhas_audio") else \
                    f"{p['vfmt']}+{p.get('afmt') or 'ba[format_id!*=drc]'}/{p['vfmt']}+ba/{p['vfmt']}"
            else:
                o["format"] = "bv*+ba[format_id!*=drc]/bv*+ba/b"
                mh = int(p["max_height"]) if "max_height" in p else int(s["max_height"] or 0)
                o["format_sort"] = [f"res:{mh}" if mh else "res", "fps", "hdr:12", "vbr", "abr"]
            o["merge_output_format"] = container
            o["writethumbnail"] = bool(s["embed_thumbnail"])
            if s["embed_subs"]:
                o.update(writesubtitles=True, subtitleslangs=["en.*", "en"], subtitlesformat="best")
                pps.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})
        pps.append({"key": "FFmpegMetadata", "add_chapters": bool(s["embed_chapters"]), "add_metadata": True})
        if o.get("writethumbnail"):
            pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        o["postprocessors"] = pps
        return o

    def _run_ytdlp(self, job):
        errors = []

        class Log:
            def debug(self, m): pass
            def info(self, m): pass
            def warning(self, m): pass
            def error(self, m): errors.append(E.clean(m))

        opts = self._ytdlp_opts(job)
        opts["logger"] = Log()
        if job.payload.get("_imp") and IMPERSONATE:
            opts["impersonate"] = IMPERSONATE
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(job.payload["url"], download=True)
        except (E.Cancelled, yt_dlp.utils.DownloadCancelled):
            raise E.Cancelled()
        except Exception as e:  # noqa: BLE001
            if job.cancel.is_set():
                raise E.Cancelled()
            if self._cookie_failed(errors[-1] if errors else str(e)):
                return self._run_ytdlp(job)
            if IMPERSONATE and not job.payload.get("_imp") and CF_RX.search(errors[-1] if errors else str(e)):
                job.payload["_imp"] = True
                job.stage = "Retrying as Chrome"
                return self._run_ytdlp(job)
            # aria2 can be refused by some CDNs; retry once with the native downloader
            if opts.get("external_downloader") and not job.payload.get("_no_aria"):
                job.payload["_no_aria"] = True
                job.stage = "Retrying without aria2"
                s_prev = self._settings.get("use_aria2")
                self._settings["use_aria2"] = False
                try:
                    return self._run_ytdlp(job)
                finally:
                    self._settings["use_aria2"] = s_prev
            raise RuntimeError(errors[-1] if errors else E.clean(e))
        if not info:
            raise RuntimeError(errors[-1] if errors else "Download failed")
        if info.get("entries"):
            info = next((e for e in info["entries"] if e), info)
        req = info.get("requested_downloads") or []
        if not job.thumb:
            job.thumb = best_thumb(info)
        if job.title == job.payload["url"]:
            job.title = info.get("title") or job.title
        job.uploader = job.uploader or info.get("channel") or info.get("uploader") or ""
        job.meta = {"title": info.get("track") or info.get("title") or "", "duration": info.get("duration"),
                    "artist": info.get("artist") or (info.get("artists") or [None])[0] or info.get("channel") or info.get("uploader") or ""}
        return (req[0].get("filepath") if req else None) or info.get("filepath") or ""

    def _run_job(self, job):
        with self._slots:
            if job.cancel.is_set():
                job.status = "cancelled"
                return
            job.status = "downloading"
            p, s = job.payload, self._settings
            folder = s["folder"]
            os.makedirs(folder, exist_ok=True)
            proxy = self._proxy()
            try:
                eng = job.engine
                if eng == "streamlink":
                    path = E.download_streamlink(job, p["url"], p.get("opt") or "best", folder, job.title, proxy)
                elif eng == "lux":
                    path = E.download_lux(job, p["url"], p.get("opt"), folder, proxy)
                elif eng == "gallery-dl":
                    path = E.download_gallery(job, p["url"], folder, proxy)
                elif eng == "you-get":
                    path = E.download_youget(job, p["url"], p.get("opt"), folder)
                elif eng == "direct" and (proxy or "").startswith("socks"):
                    # FFmpeg and aria2 can't use SOCKS: let yt-dlp fetch the stream through Tor
                    job.payload = dict(p, url=p.get("opt") or p["url"])
                    path = self._run_ytdlp(job)
                elif eng == "direct":
                    path = E.download_direct(job, p.get("opt") or p["url"], folder, job.title, p.get("referer"),
                                             proxy, int(s.get("connections") or 16))
                else:
                    path = self._run_ytdlp(job)
                job.filepath = path or ""
                job.status, job.progress, job.stage = "done", 100.0, ""
                if job.filepath and os.path.exists(job.filepath):
                    job.size = f"{os.path.getsize(job.filepath) / 1048576:.1f} MB"
            except E.Cancelled:
                job.status, job.stage = "cancelled", ""
            except Exception as e:  # noqa: BLE001
                job.status, job.stage = ("cancelled", "") if job.cancel.is_set() else ("error", "")
                job.error = E.clean(e)[:500]
            if job.status == "done" and job.kind == "audio" and s.get("save_lyrics", True) and job.filepath:
                job.status, job.stage = "processing", "Adding lyrics"
                try:
                    self._save_lyrics(job)
                except Exception:  # noqa: BLE001
                    pass
                job.status, job.stage = "done", ""
            if job.status == "done":
                self._history.insert(0, job.to_dict() | {"payload": job.payload, "finished": time.time()})
                del self._history[500:]
                save_json(HISTORY_FILE, self._history)

    # ------------------------------------------------------------------ feed
    def suggest(self, q, source="youtube"):
        """Autocomplete while typing (YouTube / YouTube Music / SoundCloud search boxes)."""
        q = (q or "").strip()
        if not q or len(q) > 120:
            return []
        key = ("sug", source, q.lower())
        hit = self._feed_cache.get(key)
        if hit:
            return hit[1]
        out = []
        if source == "music":
            try:
                out = [x for x in M.yt().get_search_suggestions(q) if isinstance(x, str)]
            except Exception:  # noqa: BLE001
                out = []
        if not out:
            try:
                from urllib.parse import quote_plus as qp
                ds = "" if source == "soundcloud" else "&ds=yt"
                _, txt, _ = E.http_get(f"https://suggestqueries.google.com/complete/search?client=firefox{ds}&q={qp(q)}",
                                       proxy=self._proxy(), timeout=8)
                out = json.loads(txt)[1]
            except Exception:  # noqa: BLE001
                out = []
        out = [x for x in out if not self._blocked("https://" + x.replace(" ", ""))][:8]
        self._feed_cache[key] = (time.time(), out)
        return out

    def suggestions(self):
        seen, chips = set(), []
        for h in self._history:
            u = (h.get("uploader") or "").strip()
            if u and u.lower() not in seen:
                seen.add(u.lower())
                chips.append({"label": u, "query": u, "personal": True})
            if len(chips) >= 6:
                break
        return chips

    def _flat_items(self, info, source):
        items = []
        for e in (info or {}).get("entries") or []:
            if not e:
                continue
            url = e.get("url") or e.get("webpage_url") or ""
            if source == "youtube":
                if e.get("ie_key") not in (None, "Youtube"):
                    continue
                if e.get("id") and "watch" not in url and "shorts" not in url:
                    url = f"https://www.youtube.com/watch?v={e['id']}"
            if self._blocked(url):
                continue
            items.append({"url": url, "title": e.get("title") or "Untitled",
                          "uploader": e.get("channel") or e.get("uploader") or "",
                          "channel_url": e.get("channel_url") or e.get("uploader_url") or "",
                          "duration": e.get("duration"), "views": e.get("view_count"),
                          "thumb": best_thumb(e), "live": e.get("live_status") == "is_live",
                          "short": "/shorts/" in (e.get("url") or "")})
        return items

    def feed(self, query, source="youtube", page=0, count=24):
        query = (query or "").strip() or "popular videos"
        key = (query.lower(), source, page)
        hit = self._feed_cache.get(key)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        start, end = page * count + 1, (page + 1) * count
        if source == "soundcloud":
            target, opts = f"scsearch{end}:{query}", {"playliststart": start, "playlistend": end}
        else:
            target = f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp=EgIQAQ%3D%3D"
            opts = {"playliststart": start, "playlistend": end}
        try:
            with yt_dlp.YoutubeDL(self._opts(extract_flat=True, socket_timeout=20, **opts)) as ydl:
                info = ydl.extract_info(target, download=False)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": E.clean(e)}
        res = {"ok": True, "items": self._flat_items(info, source), "page": page}
        self._feed_cache[key] = (time.time(), res)
        return res

    # ------------------------------------------------------------------ music
    def _safe(self, fn, *a):
        try:
            return {"ok": True, "data": fn(*a)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": E.clean(e)[:300]}

    def music_home(self):
        def go():
            shelves = M.home()
            try:
                shelves = shelves[:2] + M.charts() + shelves[2:]
            except Exception:  # noqa: BLE001
                pass
            return shelves
        return self._safe(go)

    def music_likes(self):
        return [dict(x, type="track") for x in M.likes()]

    def music_like(self, track, on=True):
        return M.like(track, on)

    def music_played(self, track):
        threading.Thread(target=M.played, args=(track,), daemon=True).start()

    def music_for_you(self):
        return self._safe(M.for_you)

    def _yt_tracks(self, target, count=20):
        """Songs via yt-dlp (works through Tor with your login, when YouTube Music sends back nothing)."""
        with yt_dlp.YoutubeDL(self._opts(extract_flat=True, playlistend=count, socket_timeout=25)) as ydl:
            info = ydl.extract_info(target, download=False)
        out = []
        for e in (info or {}).get("entries") or []:
            vid = e.get("id")
            if not vid or len(vid) != 11:
                continue
            title = re.sub(r"\s*[\(\[][^)\]]*(official|video|audio|lyric|visualizer)[^)\]]*[\)\]]", "", e.get("title") or "", flags=re.I)
            artist = re.sub(r"(VEVO|WORLDWIDE| - Topic)$", "", e.get("channel") or e.get("uploader") or "").strip()
            if " - " in title:
                a, t = title.split(" - ", 1)
                if len(a) < 40:
                    artist, title = a.strip(), t.strip()
            out.append({"type": "track", "id": vid, "title": title.strip() or vid, "artist": artist, "album": "",
                        "duration": e.get("duration"), "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "explicit": False})
        return out

    def music_search(self, q, kind=None):
        r = self._safe(M.search, q, kind)
        if T.proxy_url() and (not r["ok"] or not r["data"].get("songs")):
            try:
                songs = self._yt_tracks(f"ytsearch20:{q} song")
                if songs:
                    return {"ok": True, "data": {"top": songs[0], "songs": songs, "videos": [], "albums": [], "artists": [], "playlists": []}}
            except Exception:  # noqa: BLE001
                pass
        return r

    def music_collection(self, kind, cid):
        return self._safe(M.collection, kind, cid)

    def music_next(self, video_id):
        r = self._safe(M.up_next, video_id)
        if T.proxy_url() and (not r["ok"] or len(r["data"].get("tracks") or []) < 2):
            try:   # YouTube's own "Mix" playlist for this song
                tracks = self._yt_tracks(f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}", 30)
                if tracks:
                    return {"ok": True, "data": {"tracks": tracks, "lyrics": None}}
            except Exception:  # noqa: BLE001
                pass
        return r

    def music_lyrics(self, browse_id):
        return self._safe(M.lyrics, browse_id)

    def lyrics_for(self, title, artist="", duration=None, browse_id=None):
        return self._safe(M.full_lyrics, title, artist, duration, browse_id)

    def music_match(self, title, artist, duration=None):
        return self._safe(M.match, title, artist, duration)

    def music_prefetch(self, video_id):
        """Resolve the next song's stream in the background so it starts instantly."""
        threading.Thread(target=self.music_stream, args=(video_id,), daemon=True).start()

    def music_stream(self, video_id, fresh=False):
        """Best audio stream of a YouTube video, served through the local proxy."""
        url = f"https://www.youtube.com/watch?v={video_id}"  # music.youtube.com streams get throttled
        key = ("stream", video_id)
        hit = self._feed_cache.get(key)
        if hit and not fresh and time.time() - hit[0] < 3600:
            return hit[1]
        info = None
        for _ in range(2):
            try:
                with yt_dlp.YoutubeDL(self._opts(noplaylist=True, socket_timeout=20)) as ydl:
                    info = ydl.extract_info(url, download=False)
                break
            except Exception as e:  # noqa: BLE001
                if not self._cookie_failed(str(e)):
                    return {"ok": False, "error": E.clean(e)[:300]}
        if not info:
            return {"ok": False, "error": "Couldn't load this song"}
        good = self._working_audio(info)
        if not good:
            return {"ok": False, "error": "YouTube refused every audio stream for this song. Try again in a minute."}
        src = {"audio": streamproxy.register(good["url"], good.get("http_headers") or {"User-Agent": E.UA}, cache=True)}
        res = {"ok": True, "src": src["audio"], "duration": info.get("duration"), "url": f"https://www.youtube.com/watch?v={video_id}"}
        self._feed_cache[key] = (time.time(), res)
        return res

    def _working_audio(self, info):
        """YouTube poisons some stream links (403). Probe the audio formats in parallel, best first,
        and return the best one that actually answers."""
        import concurrent.futures as cf
        import urllib.request
        fmts = [f for f in info.get("formats") or [] if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")
                and (f.get("protocol") or "") in ("https", "http") and "drc" not in (f.get("format_id") or "")
                and f.get("ext") in ("m4a", "webm", "mp4", "mp3")]
        fmts.sort(key=lambda f: (f.get("ext") == "m4a", f.get("abr") or f.get("tbr") or 0), reverse=True)

        proxy = T.proxy_url()

        def probe(f):
            h = dict(f.get("http_headers") or {"User-Agent": E.UA})
            h["Range"] = "bytes=0-65535"
            try:
                if proxy:
                    from curl_cffi import requests as creq
                    r = creq.get(f["url"], headers=h, proxies={"http": proxy, "https": proxy}, timeout=20)
                    return r.status_code in (200, 206) and len(r.content) > 0
                with urllib.request.urlopen(urllib.request.Request(f["url"], headers=h), timeout=8) as r:
                    return r.status in (200, 206) and len(r.read(65536)) > 0
            except Exception:  # noqa: BLE001
                return False
        if not fmts:
            return None
        # YouTube refuses a freshly issued link for ~1-2 s, so probe in rounds instead of once
        ok = [False] * len(fmts)
        with cf.ThreadPoolExecutor(min(6, len(fmts))) as ex:
            for rnd in range(6):
                todo = [i for i, g in enumerate(ok) if not g]
                for i, good in zip(todo, ex.map(probe, [fmts[i] for i in todo])):
                    ok[i] = good
                if ok[0] or (rnd >= 3 and any(ok)):
                    break
                time.sleep(0.8)
        return next((f for f, good in zip(fmts, ok) if good), None)

    def spotify(self, url):
        return self._safe(M.spotify, url)

    def _save_lyrics(self, job):
        """Find lyrics for a downloaded song, embed them in the file's tags and write a synced .lrc beside it."""
        meta = getattr(job, "meta", None) or {}
        title = meta.get("title") or job.title
        artist = meta.get("artist") or job.uploader or ""
        if " - " in title and not meta.get("title"):
            artist, title = [x.strip() for x in title.split(" - ", 1)]
        ly = M.full_lyrics(title, artist, meta.get("duration"))
        synced, text = ly.get("synced") or [], ly.get("text") or ""
        if not synced and not text:
            return False
        if not text:
            text = "\n".join(x["l"] for x in synced)
        path = job.filepath
        if synced:
            lrc = [f"[ti:{title}]", f"[ar:{artist}]", "[by:Downloader]"]
            for x in synced:
                m, sec = divmod(x["t"], 60)
                lrc.append(f"[{int(m):02d}:{sec:05.2f}]{x['l']}")
            with open(os.path.splitext(path)[0] + ".lrc", "w", encoding="utf-8") as f:
                f.write("\n".join(lrc) + "\n")
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext == ".mp3":
                from mutagen.id3 import ID3, USLT
                tags = ID3(path)
                tags.delall("USLT")
                tags.add(USLT(encoding=3, lang="eng", desc="", text=text))
                tags.save(path)
            elif ext in (".m4a", ".mp4", ".m4b"):
                from mutagen.mp4 import MP4
                f = MP4(path)
                f["\xa9lyr"] = [text]
                f.save()
            elif ext in (".flac", ".ogg", ".opus"):
                import mutagen
                f = mutagen.File(path)
                f["LYRICS"] = [text]
                f.save()
        except Exception:  # noqa: BLE001
            pass
        job.label = (job.label + " · lyrics").strip(" ·")
        return True

    # ------------------------------------------------------------- local media
    def play_local(self, path):
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "The file was moved or deleted"}
        try:
            plan = M.media_plan(path)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": E.clean(e)}
        if plan["native"]:
            src = streamproxy.register_file(path)
        else:
            src = streamproxy.register_ff(path, video=plan["video"], vcopy=plan["vcopy"], acopy=plan["acopy"],
                                          has_audio=plan["has_audio"])
        cover = "" if plan["video"] else M.cover_art(path)
        return {"ok": True, "src": src, "seek_reload": not plan["native"], "cover": cover, "path": path,
                "thumbs": streamproxy.thumb_url(path), **plan}

    def open_media_file(self):
        exts = "*.mp4;*.mkv;*.webm;*.mov;*.avi;*.wmv;*.flv;*.m4v;*.ts;*.mts;*.3gp;*.mpg;*.mpeg;*.ogv;" \
               "*.mp3;*.m4a;*.flac;*.wav;*.ogg;*.opus;*.aac;*.wma;*.ape;*.aiff;*.ac3;*.dts;*.mka;*.wv;*.amr"
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, directory=self._settings["folder"],
                                            file_types=(f"Media files ({exts})", "All files (*.*)"))
        return list(r or [])

    def library(self):
        """Media files in the download folder, newest first."""
        folders = [self._settings["folder"]]
        if self._settings.get("local_music"):
            folders.append(os.path.join(os.path.expanduser("~"), "Music"))
        out, seen = [], set()
        for folder in folders:
          try:
            for root, _, files in os.walk(folder):
                if os.path.basename(root).startswith(".tmp-"):
                    continue
                for f in files:
                    ext = os.path.splitext(f)[1].lower()
                    if ext in M.AUDIO_EXT or ext in (".mp4", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv", ".m4v", ".ts", ".3gp", ".mpg", ".ogv"):
                        p = os.path.join(root, f)
                        if p.lower() in seen:
                            continue
                        seen.add(p.lower())
                        st = os.stat(p)
                        out.append({"path": p, "name": re.sub(r"\s*\[[\w-]{11}\]$", "", os.path.splitext(f)[0]), "ext": ext[1:].upper(), "size": st.st_size,
                                    "mtime": st.st_mtime, "audio": ext in M.AUDIO_EXT,
                                    "thumb": streamproxy.thumb_url(p), "local": folder != self._settings["folder"]})
          except OSError:
            pass
        out.sort(key=lambda x: x["mtime"], reverse=True)
        return out[:1000]

    # --------------------------------------------------------------- browser
    def open_browser(self, url=None):
        """Open a page in the Private Browser built into the main window."""
        import browser
        try:
            self._on_ui(lambda: browser.embedded(self, url))
        except Exception as e:  # noqa: BLE001
            self._notify(f"Couldn't open the browser: {E.clean(e)[:120]}", "err")
            return False
        return True

    def _bw(self):
        import browser
        return next((b for b in browser.BrowserWindow.instances if getattr(b, "embedded", False)), None)

    def bw(self, msg):
        b = self._bw()
        if b is None:
            if msg.get("t") in ("newtab", "nav", "open"):
                return self.open_browser(msg.get("url") or None)
            return False
        self._on_ui(lambda: b.handle(msg))
        return True

    def bw_place(self, x, y, w, h, show):
        b = self._bw()
        if b:
            self._on_ui(lambda: b.place(x, y, w, h, show))

    def bw_cover(self, on):
        b = self._bw()
        if b:
            self._on_ui(lambda: b.cover(bool(on)))

    def bw_push(self):
        b = self._bw()
        if b:
            self._on_ui(b.push)
        return bool(b and b.tabs)

    def _reset_embedded(self):
        """Proxy / Tor changed: the page engine has to restart with the new network settings."""
        browser = sys.modules.get("browser")      # not loaded yet = nothing to reset (and never import it off the UI thread)
        if browser is None or not self._window or not getattr(self._window, "native", None):
            return
        for b in [x for x in browser.BrowserWindow.instances if getattr(x, "embedded", False)]:
            def kill(b=b):
                for t in b.tabs:
                    try:
                        t.wv.Dispose()
                    except Exception:  # noqa: BLE001
                        pass
                b.tabs, b.active = [], None
                b.form.Controls.Remove(b.content)
                b.content.Dispose()
                browser.BrowserWindow.instances.remove(b)
            self._on_ui(kill)
        self._js("window.bw && bw.state({t:'state',tabs:[],active:null,url:''})")

    def win_fullscreen_ui(self, on):
        self._js(f"window.bw && bw.fullscreen({'true' if on else 'false'})")
        self.win_fullscreen(on)

    def open_browser_window(self, url=None):
        import browser
        try:
            self._on_ui(lambda: browser.open_window(self, url))
        except Exception as e:  # noqa: BLE001
            self._notify(f"Couldn't open the browser: {E.clean(e)[:120]}", "err")
            return False
        return True

    def sign_in(self, url=None):
        """Sign in to sites inside the app (Chrome locks its own cookies). Downloads then use that login."""
        import browser
        url = url or "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F"
        self.set_settings({"cookies": "app"})
        try:
            self._on_ui(lambda: browser.open_window(self, url, login=True))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": E.clean(e)}
        return {"ok": True}

    def sign_in_status(self):
        p = os.path.join(DATA_DIR, "cookies.txt")
        if not os.path.exists(p):
            return {"signed": False}
        sites = set()
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) == 7 and re.search(r"SID|sessionid|auth_token|LOGIN_INFO|ds_user_id|reddit_session|sessionId", parts[5]):
                    sites.add(".".join(parts[0].replace("#HttpOnly_", "").strip(".").split(".")[-2:]))
        return {"signed": bool(sites), "sites": sorted(sites), "updated": os.path.getmtime(p)}

    def sign_out(self):
        for p in (os.path.join(DATA_DIR, "cookies.txt"),):
            try:
                os.remove(p)
            except OSError:
                pass
        import shutil
        shutil.rmtree(os.path.join(DATA_DIR, "browser", "login"), ignore_errors=True)
        self.set_settings({"cookies": "none"})
        return True

    def browser_status(self):
        import browser
        return [{"seen": b.seen, "bar_h": b.bar_h, "embedded": getattr(b, "embedded", False), "visible": b.content.Visible, "bounds": [b.content.Left, b.content.Top, b.content.Width, b.content.Height], "tor": b.tor, "login": b.login, "tabs": [t.info() | {"blocked": t.blocked, "media": len(t.media)} for t in b.tabs]}
                for b in browser.BrowserWindow.instances]


def main():
    settings = DEFAULTS | load_json(SETTINGS_FILE, {})
    if settings.get("tor"):
        # pictures in the main window go through Tor too (nothing loads until Tor is connected)
        extra = (f" --proxy-server=socks5://127.0.0.1:{T.FIXED_PORT}"
                 " --force-webrtc-ip-handling-policy=disable_non_proxied_udp"
                 " --webrtc-ip-handling-policy=disable_non_proxied_udp"
                 " --host-resolver-rules=\"MAP * ~NOTFOUND , EXCLUDE 127.0.0.1\"")
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "") + extra).strip()
        Api._ui_tor = True
    try:  # own taskbar identity, so Windows shows the Downloader icon instead of Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ZaminNaqvi.Downloader")
    except Exception:  # noqa: BLE001
        pass
    # the UI files change with every update: never serve a stale cached copy of them
    import shutil
    for sub in ("Cache", "Code Cache", "Service Worker"):
        shutil.rmtree(os.path.join(DATA_DIR, "webview", "EBWebView", "Default", sub), ignore_errors=True)
    streamproxy.FFMPEG = E.tool("ffmpeg")
    streamproxy.start()
    api = Api()
    dark = api._is_dark()
    window = webview.create_window(
        APP_NAME, os.path.join(UI_DIR, "index.html"), js_api=api,
        width=1240, height=820, min_size=(900, 600), frameless=True, easy_drag=False,
        background_color="#1C1C1E" if dark else "#F2F2F4", text_select=False,
    )
    api._window = window
    api._net_guard()
    window.events.shown += api._style_window
    window.events.loaded += api._guard_main_window
    if api._settings.get("tor"):            # start Tor once the window exists
        def tor_later():
            br = api._settings.get("tor_bridges") or None
            T.start(br if br in ("obfs4", "snowflake", "meek") else None, on_ready=api._tor_ready)
        window.events.shown += lambda: threading.Thread(target=tor_later, daemon=True).start()
    webview.start(http_server=True, private_mode=False, storage_path=os.path.join(DATA_DIR, "webview"),
                  icon=os.path.join(BASE_DIR, "assets", "icon.ico"))


if __name__ == "__main__":
    main()
