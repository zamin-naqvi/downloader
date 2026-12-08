"""Private, Chromium-based browser window with tabs.

Built straight on WebView2 (the same engine as Edge/Chrome) through WinForms:
  * one WebView2 for the tab strip / address bar (ui/browser.html)
  * one WebView2 per tab, all sharing a hardened, separate profile

Privacy: tracker & ad blocking (65k-domain list), Edge "Strict" tracking prevention,
fingerprint noise (canvas / WebGL / audio / hardware), InPrivate sessions wiped on
close, HTTPS-only upgrades, WebRTC IP-leak protection, Global Privacy Control,
pop-up blocking, optional proxy (e.g. Tor at socks5://127.0.0.1:9050).
"""
import ctypes
import hashlib
import json
import os
import secrets
import urllib.parse

import clr
from webview.util import interop_dll_path

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")
clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.Core.dll"))
clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.WinForms.dll"))

import System.Windows.Forms as WinForms  # noqa: E402
from System.Drawing import Color, Icon, Point, Size  # noqa: E402
from Microsoft.Web.WebView2.Core import (  # noqa: E402
    CoreWebView2PreferredColorScheme,
    CoreWebView2TrackingPreventionLevel,
    CoreWebView2WebResourceContext,
    CoreWebView2WebResourceRequestSourceKinds,
)
from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2  # noqa: E402

import engines as E  # noqa: E402

SEARCH = {
    "duckduckgo": "https://duckduckgo.com/?q={}",
    "brave": "https://search.brave.com/search?q={}",
    "startpage": "https://www.startpage.com/do/search?q={}",
    "google": "https://www.google.com/search?q={}",
}
MEDIA_EXT = (".m3u8", ".mpd", ".mp4", ".webm", ".m4v", ".mov", ".mp3", ".m4a")

# Injected before any page script runs. Adds per-session noise so sites can't
# build a stable fingerprint, and hides hardware details.
FP_SCRIPT = r"""
(() => {
  const seed = %SEED%;
  let s = seed;
  const rnd = () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 1000) / 1000; };
  const def = (o, k, v) => { try { Object.defineProperty(o, k, { get: () => v, configurable: true }); } catch (e) {} };
  // hardware
  def(Navigator.prototype, 'hardwareConcurrency', 8);
  def(Navigator.prototype, 'deviceMemory', 8);
  def(Navigator.prototype, 'globalPrivacyControl', true);
  def(Navigator.prototype, 'doNotTrack', '1');
  try { delete Navigator.prototype.getBattery; } catch (e) {}
  if (navigator.getBattery) def(Navigator.prototype, 'getBattery', undefined);
  // canvas
  const noisify = (canvas) => {
    try {
      const ctx = canvas.getContext('2d');
      if (!ctx || !canvas.width || !canvas.height) return;
      const w = Math.min(canvas.width, 16), h = Math.min(canvas.height, 16);
      const img = ctx.getImageData(0, 0, w, h);
      for (let i = 0; i < img.data.length; i += 4) img.data[i] = img.data[i] ^ (rnd() > 0.5 ? 1 : 0);
      ctx.putImageData(img, 0, 0);
    } catch (e) {}
  };
  const toDataURL = HTMLCanvasElement.prototype.toDataURL;
  HTMLCanvasElement.prototype.toDataURL = function (...a) { noisify(this); return toDataURL.apply(this, a); };
  const toBlob = HTMLCanvasElement.prototype.toBlob;
  HTMLCanvasElement.prototype.toBlob = function (...a) { noisify(this); return toBlob.apply(this, a); };
  const getImageData = CanvasRenderingContext2D.prototype.getImageData;
  CanvasRenderingContext2D.prototype.getImageData = function (...a) {
    const d = getImageData.apply(this, a);
    for (let i = 0; i < d.data.length; i += 97) d.data[i] = d.data[i] ^ 1;
    return d;
  };
  // WebGL vendor / renderer
  const patchGL = (proto) => {
    if (!proto) return;
    const gp = proto.getParameter;
    proto.getParameter = function (p) {
      if (p === 37445) return 'Google Inc. (Intel)';
      if (p === 37446) return 'ANGLE (Intel, Intel(R) UHD Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)';
      return gp.call(this, p);
    };
  };
  patchGL(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
  patchGL(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
  // audio
  if (window.AnalyserNode) {
    const gf = AnalyserNode.prototype.getFloatFrequencyData;
    AnalyserNode.prototype.getFloatFrequencyData = function (arr) { gf.call(this, arr); for (let i = 0; i < arr.length; i += 50) arr[i] += rnd() * 0.0001; };
  }
  if (window.AudioBuffer) {
    const gc = AudioBuffer.prototype.getChannelData;
    AudioBuffer.prototype.getChannelData = function (...a) { const d = gc.apply(this, a); for (let i = 0; i < d.length; i += 500) d[i] += rnd() * 1e-7; return d; };
  }
})();
"""

BLOCK_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Blocked</title><style>
body{margin:0;height:100vh;display:grid;place-items:center;font-family:Inter,"Segoe UI",sans-serif;background:%BG%;color:%FG%}
.c{text-align:center;max-width:420px;padding:24px}.i{width:64px;height:64px;border-radius:18px;margin:0 auto 18px;display:grid;place-items:center;background:#ff5a5f;color:#fff;font-size:30px;box-shadow:0 10px 30px rgba(255,90,95,.35)}
h1{font-size:22px;margin:0 0 8px;letter-spacing:-.02em}p{color:#86868b;line-height:1.5;margin:0;font-size:14px}</style></head>
<body><div class="c"><div class="i">&#9888;</div><h1>This site is blocked</h1><p>%HOST% is an adult website. Adult sites are blocked in Settings &rsaquo; Safety.</p></div></body></html>"""


def same_site(a, b):
    a, b = (a or "").lower(), (b or "").lower()
    ra, rb = ".".join(a.split(".")[-2:]), ".".join(b.split(".")[-2:])
    return ra == rb


class Tab:
    def __init__(self, br, url):
        self.br = br
        self.id = secrets.token_hex(4)
        self.url = url
        self.title = "New tab"
        self.favicon = ""
        self.loading = True
        self.blocked = 0
        self.media = []
        self.core = None
        wv = WebView2()
        wv.CreationProperties = br.props
        wv.Dock = WinForms.DockStyle.Fill
        wv.DefaultBackgroundColor = br.bg_color()
        wv.Visible = False
        wv.CoreWebView2InitializationCompleted += self._ready
        br.content.Controls.Add(wv)
        self.wv = wv
        wv.EnsureCoreWebView2Async(None)

    @property
    def host(self):
        return E.host_of(self.url)

    # ------------------------------------------------------------ setup
    def _ready(self, sender, args):
        if not args.IsSuccess:
            self.title = "Couldn't start the browser engine"
            self.br.push()
            return
        c = self.core = self.wv.CoreWebView2
        st = c.Settings
        st.IsPasswordAutosaveEnabled = False
        st.IsGeneralAutofillEnabled = False
        st.IsStatusBarEnabled = True
        st.AreBrowserAcceleratorKeysEnabled = True
        st.UserAgent = E.UA
        try:
            c.Profile.PreferredTrackingPreventionLevel = (CoreWebView2TrackingPreventionLevel.Strict
                                                         if self.br.opt("browser_trackers")
                                                         else CoreWebView2TrackingPreventionLevel.Balanced)
            c.Profile.PreferredColorScheme = (CoreWebView2PreferredColorScheme.Dark if self.br.dark
                                              else CoreWebView2PreferredColorScheme.Light)
        except Exception:
            pass
        if self.br.opt("browser_fingerprint"):
            c.AddScriptToExecuteOnDocumentCreatedAsync(FP_SCRIPT.replace("%SEED%", str(self.br.seed)))
        c.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                                        CoreWebView2WebResourceRequestSourceKinds.All)
        c.WebResourceRequested += self._on_request
        c.NavigationStarting += self._on_nav_start
        c.NavigationCompleted += self._on_nav_done
        c.SourceChanged += self._on_source
        c.DocumentTitleChanged += self._on_title
        c.HistoryChanged += lambda s, e: self.br.push()
        c.FaviconChanged += self._on_favicon
        c.NewWindowRequested += self._on_new_window
        c.ContainsFullScreenElementChanged += lambda s, e: self.br.set_fullscreen(c.ContainsFullScreenElement)
        c.DownloadStarting += self._on_download
        self.navigate(self.url)

    def navigate(self, url):
        self.url = url
        if self.core:
            try:
                self.core.Navigate(url)
            except Exception:
                self.core.Navigate(self.br.search_url(url))

    # ------------------------------------------------------------ events
    def _on_request(self, sender, e):
        try:
            uri = e.Request.Uri
            ctx = e.ResourceContext
            if not uri.startswith("http"):
                return
            host = E.host_of(uri)
            self.br.seen += 1
            if ctx != CoreWebView2WebResourceContext.Document and self.br.opt("browser_trackers") \
                    and not same_site(host, self.host) and E.TRACKERS.match(host):
                e.Response = self.core.Environment.CreateWebResourceResponse(None, 403, "Blocked", "")
                self.blocked += 1
                self.br.push_soon()
                return
            low = uri.lower().split("?")[0]
            if ctx == CoreWebView2WebResourceContext.Media or low.endswith(MEDIA_EXT):
                if not any(m["url"] == uri for m in self.media) and len(self.media) < 40 \
                        and not low.endswith((".ts", ".m4s")) and "/range/" not in low:
                    kind = "HLS" if low.endswith(".m3u8") else "DASH" if low.endswith(".mpd") else \
                        os.path.splitext(low)[1].lstrip(".").upper() or "Media"
                    self.media.append({"url": uri, "kind": kind, "name": os.path.basename(low)[:60] or host})
                    self.br.push_soon()
            if self.br.opt("browser_gpc"):
                e.Request.Headers.SetHeader("Sec-GPC", "1")
                e.Request.Headers.SetHeader("DNT", "1")
        except Exception:
            pass

    def _on_nav_start(self, sender, e):
        uri = e.Uri or ""
        host = E.host_of(uri)
        if self.br.opt("block_adult") and uri.startswith("http") and E.is_adult(uri):
            e.Cancel = True
            page = BLOCK_PAGE.replace("%HOST%", host).replace("%BG%", "#1c1c1e" if self.br.dark else "#f5f5f7") \
                .replace("%FG%", "#f5f5f7" if self.br.dark else "#1d1d1f")
            self.core.NavigateToString(page)
            self.title, self.url = "Blocked", uri
            self.br.push()
            return
        if self.br.opt("browser_https_only") and uri.startswith("http://") and host not in ("127.0.0.1", "localhost"):
            e.Cancel = True
            self.core.Navigate("https://" + uri[7:])
            return
        if not e.IsRedirected:
            self.blocked, self.media = 0, []
        self.loading = True
        self.br.push()

    def _on_nav_done(self, sender, e):
        self.loading = False
        self.br.push()
        if self.br.login:
            self.br.export_soon()

    def _on_source(self, sender, e):
        self.url = self.core.Source
        self.br.push()

    def _on_title(self, sender, e):
        self.title = self.core.DocumentTitle or self.url
        self.br.push()

    def _on_favicon(self, sender, e):
        self.favicon = self.core.FaviconUri or ""
        self.br.push()

    def _on_new_window(self, sender, e):
        e.Handled = True
        if e.IsUserInitiated:
            self.br.new_tab(e.Uri)
        else:
            self.blocked += 1  # silent pop-up
            self.br.push_soon()

    def _on_download(self, sender, e):
        try:
            folder = self.br.api._settings["folder"]
            os.makedirs(folder, exist_ok=True)
            e.ResultFilePath = os.path.join(folder, os.path.basename(e.ResultFilePath))
        except Exception:
            pass

    def info(self):
        return {"id": self.id, "title": self.title, "url": self.url, "favicon": self.favicon,
                "loading": self.loading}


class BrowserWindow:
    instances = []

    def __init__(self, api, url=None, login=False, embedded=False):
        self.api = api
        self.login = login          # sign-in window: keeps cookies, exports them for downloads
        self.embedded = embedded    # lives inside the main window (Private Browser page)
        self.s = api._settings
        self.dark = api._is_dark()
        self.seed = secrets.randbelow(2 ** 31 - 1) + 1
        self.tabs, self.active = [], None
        self.seen = 0
        self._push_pending = False
        self.base = api._ui_base()

        # hardened shared profile for all tabs
        args = ["--disable-features=ElasticOverscroll,InterestFeedContentSuggestions,PrivacySandboxAdsAPIs,"
                "BrowsingTopics,Fledge,AttributionReportingCrossAppWeb,InterestCohortAPI",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--disable-background-networking", "--no-pings"]
        tor_url = api._proxy() if (api._proxy() or "").startswith("socks") else None
        if tor_url or self.s.get("proxy"):
            p = (tor_url or self.s["proxy"]).replace("socks5h://", "socks5://")
            args.append(f"--proxy-server={p}")
            args.append("--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1")   # DNS only through the proxy
        self.tor = bool(tor_url)
        arg_str = " ".join(args)
        private = bool(self.s.get("browser_clear_on_close", True)) and not login
        tag = "login" if login else hashlib.sha1((arg_str + str(private)).encode()).hexdigest()[:8]
        self.props = CoreWebView2CreationProperties()
        self.props.UserDataFolder = os.path.join(api.data_dir, "browser", tag)
        self.props.AdditionalBrowserArguments = arg_str
        self.props.set_IsInPrivateModeEnabled(private)
        self.props.ProfileName = "private"
        self.overlay = False
        self.covered = False
        self.shown = False
        self.bar_h = 0
        if embedded:
            self.form = api._window.native
            self.main_wv = self.form.webview
            self.content = WinForms.Panel()
            self.content.BackColor = self.bg_color()
            self.content.Visible = False
            self.form.Controls.Add(self.content)
            self.content.BringToFront()
            self.chrome = None
            self._first_url = url
            BrowserWindow.instances.append(self)
            return
        f = self.form = WinForms.Form()
        f.Text = "Downloader Browser"
        scale = max(1.0, f.DeviceDpi / 96.0) if hasattr(f, "DeviceDpi") else 1.0
        self.scale = scale
        wa = WinForms.Screen.PrimaryScreen.WorkingArea    # fit the screen (physical pixels)
        f.Size = Size(min(int(1280 * scale), int(wa.Width * 0.92)), min(int(840 * scale), int(wa.Height * 0.92)))
        f.MinimumSize = Size(int(640 * scale), int(420 * scale))
        f.StartPosition = WinForms.FormStartPosition.CenterScreen
        f.BackColor = self.bg_color()
        ico = os.path.join(E.BASE_DIR, "assets", "icon.ico")
        if os.path.exists(ico):
            f.Icon = Icon(ico)

        self.content = WinForms.Panel()
        self.content.Dock = WinForms.DockStyle.Fill
        self.content.BackColor = self.bg_color()

        self.chrome = WebView2()
        # the toolbar floats over the page (not docked) so its menus can expand over the page
        self.bar_h = int(120 * scale)
        self.overlay = False
        self.chrome.Location = Point(0, 0)
        self.chrome.Anchor = WinForms.AnchorStyles.Top | WinForms.AnchorStyles.Left | WinForms.AnchorStyles.Right
        self.chrome.Height = self.bar_h
        self.content.Padding = WinForms.Padding(0, self.bar_h, 0, 0)
        self.chrome.DefaultBackgroundColor = self.bg_color()
        ui_props = CoreWebView2CreationProperties()
        ui_props.UserDataFolder = os.path.join(api.data_dir, "browser-ui")
        self.chrome.CreationProperties = ui_props
        self.chrome.CoreWebView2InitializationCompleted += self._chrome_ready

        f.Controls.Add(self.content)
        f.Controls.Add(self.chrome)
        self.chrome.BringToFront()
        self.chrome.Width = f.ClientSize.Width
        f.Resize += self._on_resize
        f.FormClosed += self._closed
        f.Show()
        bring_to_front(f)
        self._dark_titlebar()
        self.chrome.EnsureCoreWebView2Async(None)
        self._first_url = url
        BrowserWindow.instances.append(self)

    # ------------------------------------------------------------ helpers
    def opt(self, k):
        if self.login and k in ("browser_fingerprint", "browser_trackers"):
            return False            # sign-in pages break with noise / blocked scripts
        return bool(self.api._settings.get(k, True))

    # ------------------------------------------------------------ cookies -> downloads
    def export_cookies(self):
        """Write this profile's cookies as cookies.txt (Netscape) so yt-dlp downloads as the signed-in user."""
        tab = next((t for t in self.tabs if t.core), None)
        if not tab:
            return
        from System import Action, DateTimeOffset
        from System.Collections.Generic import List
        from System.Threading.Tasks import Task, TaskScheduler
        from Microsoft.Web.WebView2.Core import CoreWebView2Cookie

        def done(task):
            try:
                lines = ["# Netscape HTTP Cookie File", "# Exported by Downloader from its sign-in browser", ""]
                n = 0
                for c in task.Result:
                    dom = c.Domain or ""
                    exp = 0 if c.IsSession else max(0, int(DateTimeOffset(c.Expires).ToUnixTimeSeconds()))
                    lines.append("\t".join([("#HttpOnly_" if c.IsHttpOnly else "") + dom, "TRUE" if dom.startswith(".") else "FALSE",
                                            c.Path or "/", "TRUE" if c.IsSecure else "FALSE", str(exp), c.Name, c.Value]))
                    n += 1
                path = os.path.join(self.api.data_dir, "cookies.txt")
                with open(path + ".tmp", "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                os.replace(path + ".tmp", path)
                self.cookie_count = n
            except Exception:
                pass
        tab.core.CookieManager.GetCookiesAsync("").ContinueWith(
            Action[Task[List[CoreWebView2Cookie]]](done), TaskScheduler.FromCurrentSynchronizationContext())

    def export_soon(self):
        t = WinForms.Timer()
        t.Interval = 1500

        def fire(s, e):
            t.Stop()
            t.Dispose()
            self.export_cookies()
        t.Tick += fire
        t.Start()

    # ------------------------------------------------------------ bookmarks
    def bookmarks(self):
        return list(self.api._settings.get("bookmarks") or [])

    def toggle_bookmark(self, tab):
        bm = self.bookmarks()
        if any(x["url"] == tab.url for x in bm):
            bm = [x for x in bm if x["url"] != tab.url]
        else:
            bm.append({"url": tab.url, "title": (tab.title or tab.host)[:60], "favicon": tab.favicon})
        self.api.set_settings({"bookmarks": bm[:60]})

    def bg_color(self):
        return Color.FromArgb(255, 28, 28, 30) if self.dark else Color.FromArgb(255, 245, 245, 247)

    def _dark_titlebar(self):
        try:
            v = ctypes.c_int(1 if self.dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.form.Handle.ToInt32(), 20, ctypes.byref(v), 4)
        except Exception:
            pass

    def newtab_url(self):
        return self.base + "newtab.html?s=" + self.api._settings.get("browser_search", "duckduckgo")

    def search_url(self, text):
        tpl = SEARCH.get(self.api._settings.get("browser_search", "duckduckgo"), SEARCH["duckduckgo"])
        return tpl.format(urllib.parse.quote_plus(text))

    def resolve(self, text):
        text = (text or "").strip()
        if not text:
            return self.newtab_url()
        if text.startswith(("http://", "https://", "about:", "edge:")):
            return text
        if " " not in text and "." in text and not text.endswith("."):
            return "https://" + text
        return self.search_url(text)

    # ------------------------------------------------------------ chrome UI
    def _chrome_ready(self, sender, args):
        if not args.IsSuccess:
            return
        c = self.chrome.CoreWebView2
        c.Settings.AreDefaultContextMenusEnabled = False
        c.Settings.IsZoomControlEnabled = False
        c.Settings.AreDevToolsEnabled = False
        c.WebMessageReceived += self._on_msg
        c.Navigate(self.base + f"browser.html?theme={'dark' if self.dark else 'light'}")

    def _on_msg(self, sender, e):
        try:
            m = json.loads(e.TryGetWebMessageAsString())
        except Exception:
            return
        self.handle(m)

    def handle(self, m):
        t, tab = m.get("t"), self.active
        if t == "hello":
            if not self.tabs:
                self.new_tab(self._first_url)
            else:
                self.push()
        elif t == "nav" and tab:
            tab.navigate(self.resolve(m.get("url")))
        elif t == "back" and tab and tab.core and tab.core.CanGoBack:
            tab.core.GoBack()
        elif t == "fwd" and tab and tab.core and tab.core.CanGoForward:
            tab.core.GoForward()
        elif t == "reload" and tab and tab.core:
            tab.core.Reload()
        elif t == "stop" and tab and tab.core:
            tab.core.Stop()
        elif t == "home" and tab:
            tab.navigate(self.newtab_url())
        elif t == "newtab":
            self.new_tab(m.get("url"))
        elif t == "select":
            self.select(m.get("id"))
        elif t == "close":
            self.close_tab(m.get("id"))
        elif t == "grab" and tab:
            self.api._receive_link(tab.url)
        elif t == "grabmedia" and tab:
            self.api.download({"engine": "direct", "opt": m.get("url"), "url": tab.url, "title": tab.title,
                               "referer": tab.url, "kind": "video", "label": m.get("kind", "Media")})
            self.api._notify(f"Downloading {m.get('kind', 'media')} from {tab.host}")
        elif t == "zoom" and tab:
            z = {"in": min(3.0, tab.wv.ZoomFactor + 0.1), "out": max(0.3, tab.wv.ZoomFactor - 0.1), "reset": 1.0}
            tab.wv.ZoomFactor = z.get(m.get("v"), 1.0)
        elif t == "devtools" and tab and tab.core:
            tab.core.OpenDevToolsWindow()
        elif t == "clear" and tab and tab.core:
            tab.core.Profile.ClearBrowsingDataAsync()
            self.api._notify("Browsing data cleared")
        elif t == "app":
            self.api._focus_main()
        elif t == "height":
            h = int(m.get("px") or 0)
            if 40 <= h <= 400 and h != self.bar_h:
                self.bar_h = h
                self.content.Padding = WinForms.Padding(0, h, 0, 0)
                if not self.overlay:
                    self.chrome.Height = h
            return
        elif t == "overlay":
            self.set_overlay(bool(m.get("on")))
            return
        elif t == "bookmark" and tab:
            self.toggle_bookmark(tab)
        elif t == "open":
            (tab.navigate(self.resolve(m.get("url"))) if tab and not m.get("newtab") else self.new_tab(m.get("url")))
        elif t == "move":
            x = next((q for q in self.tabs if q.id == m.get("id")), None)
            if x:
                self.tabs.remove(x)
                self.tabs.insert(max(0, min(int(m.get("to", 0)), len(self.tabs))), x)
        elif t == "duplicate" and tab:
            self.new_tab(tab.url)
        elif t == "cycle" and self.tabs and tab:
            i = (self.tabs.index(tab) + int(m.get("d", 1))) % len(self.tabs)
            self.select(self.tabs[i].id)
        elif t == "setopt":
            k = m.get("k")
            if k in ("browser_trackers", "browser_fingerprint", "browser_https_only", "browser_gpc", "browser_clear_on_close",
                     "block_adult", "browser_search", "browser_bookmarks_bar"):
                self.api.set_settings({k: m.get("v")})
                if k in ("browser_fingerprint", "browser_trackers") and tab and tab.core:
                    tab.core.Reload()
        elif t == "tor":
            self.api.tor_set(bool(m.get("v")))
            self.api._notify("Tor is turning " + ("on. Open a new browser window once it is connected." if m.get("v") else "off."), "info")
        elif t == "signin":
            self.api.sign_in()
        self.push()

    def push_soon(self):
        if self._push_pending:
            return
        self._push_pending = True
        t = WinForms.Timer()
        t.Interval = 250

        def fire(s, e):
            t.Stop()
            t.Dispose()
            self._push_pending = False
            self.push()
        t.Tick += fire
        t.Start()

    def push(self):
        if self.embedded:
            c = None
        else:
            try:
                c = self.chrome.CoreWebView2
            except Exception:
                return
            if c is None:
                return
        a = self.active
        url = a.url if a else ""
        if url.startswith(self.base):
            url = ""
        state = {
            "t": "state",
            "tabs": [t.info() for t in self.tabs],
            "active": a.id if a else None,
            "url": url,
            "secure": url.startswith("https://"),
            "canBack": bool(a and a.core and a.core.CanGoBack),
            "canFwd": bool(a and a.core and a.core.CanGoForward),
            "loading": bool(a and a.loading),
            "blocked": a.blocked if a else 0,
            "media": a.media[-12:] if a else [],
            "bookmarks": self.bookmarks(),
            "bookmarked": bool(a and any(x["url"] == a.url for x in self.bookmarks())),
            "bar": bool(self.api._settings.get("browser_bookmarks_bar", True)),
            "login": self.login,
            "zoom": round(a.wv.ZoomFactor * 100) if a else 100,
            "search": self.api._settings.get("browser_search", "duckduckgo"),
            "adult": bool(self.api._settings.get("block_adult", True)),
            "torState": __import__("tor").state.get("status"),
            "shield": {"trackers": self.opt("browser_trackers"), "fingerprint": self.opt("browser_fingerprint"),
                       "https": self.opt("browser_https_only"), "private": self.opt("browser_clear_on_close"),
                       "proxy": bool(self.api._settings.get("proxy")), "tor": self.tor, "gpc": self.opt("browser_gpc")},
        }
        if self.embedded:
            try:
                self.main_wv.CoreWebView2.ExecuteScriptAsync("window.bw && bw.state(" + json.dumps(state) + ")")
            except Exception:
                pass
            return
        try:
            c.PostWebMessageAsJson(json.dumps(state))
        except Exception:
            pass
        title = (a.title if a else "") or "Browser"
        self.form.Text = f"{title} – Downloader Browser"

    # ------------------------------------------------------------ embedded placement
    def place(self, x, y, w, h, show):
        """Position the page area (physical pixels) inside the main window; show/hide it."""
        from System.Drawing import Rectangle
        self.rect = Rectangle(int(x), int(y), max(1, int(w)), max(1, int(h)))
        if not getattr(self, "fs", False):
            self.content.Bounds = self.rect
        self.shown = bool(show)
        self.content.Visible = self.shown and not self.covered and bool(self.tabs)
        if self.content.Visible:
            self.content.BringToFront()

    def cover(self, on):
        """Something in the app UI (menu, dialog, toast...) must appear above the page: swap the native
        page for a screenshot of it, because HTML can't draw over a native window."""
        if on == self.covered:
            return
        self.covered = on
        tab = self.active
        if not on:
            self.content.Visible = self.shown and bool(self.tabs)
            if self.content.Visible:
                self.content.BringToFront()
            self.main_wv.CoreWebView2.ExecuteScriptAsync("window.bw && bw.snap(null)")
            return
        if not (tab and tab.core and self.content.Visible):
            return
        import base64
        from System import Action
        from System.IO import MemoryStream
        from System.Threading.Tasks import Task, TaskScheduler
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        ms = MemoryStream()

        def done(task):
            try:
                img = "data:image/jpeg;base64," + base64.b64encode(bytes(ms.ToArray())).decode()
                self.main_wv.CoreWebView2.ExecuteScriptAsync("window.bw && bw.snap(" + json.dumps(img) + ")")
            except Exception:
                pass
            if self.covered:
                self.content.Visible = False
        tab.core.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Jpeg, ms).ContinueWith(
            Action[Task](done), TaskScheduler.FromCurrentSynchronizationContext())

    def _on_resize(self, sender, e):
        self.chrome.Width = self.form.ClientSize.Width
        if self.overlay:
            self.chrome.Height = self.form.ClientSize.Height

    def set_overlay(self, on):
        """Menus open: grow the toolbar over the page, showing a snapshot of the page behind them."""
        if on == self.overlay:
            return
        self.overlay = on
        if not on:
            self.chrome.Height = self.bar_h
            return
        tab = self.active
        grow = lambda: setattr(self.chrome, "Height", self.form.ClientSize.Height)  # noqa: E731
        if not (tab and tab.core):
            grow()
            return
        import base64
        from System import Action
        from System.IO import MemoryStream
        from System.Threading.Tasks import Task, TaskScheduler
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        ms = MemoryStream()

        def done(task):
            try:
                img = "data:image/jpeg;base64," + base64.b64encode(bytes(ms.ToArray())).decode()
                self.chrome.CoreWebView2.PostWebMessageAsJson(json.dumps({"t": "backdrop", "src": img}))
            except Exception:
                pass
            if self.overlay:
                grow()
        tab.core.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Jpeg, ms).ContinueWith(
            Action[Task](done), TaskScheduler.FromCurrentSynchronizationContext())

    # ------------------------------------------------------------ tabs
    def new_tab(self, url=None):
        t = Tab(self, self.resolve(url) if url else self.newtab_url())
        self.tabs.append(t)
        self.select(t.id)
        return t

    def select(self, tid):
        if self.embedded:
            self.content.Visible = self.shown and not self.covered
            if self.content.Visible:
                self.content.BringToFront()
        for t in self.tabs:
            if t.id == tid:
                self.active = t
                t.wv.Visible = True
                t.wv.BringToFront()
                t.wv.Focus()
            else:
                t.wv.Visible = False
        self.push()

    def close_tab(self, tid):
        t = next((x for x in self.tabs if x.id == tid), None)
        if not t:
            return
        i = self.tabs.index(t)
        self.tabs.remove(t)
        self.content.Controls.Remove(t.wv)
        t.wv.Dispose()
        if not self.tabs:
            if self.embedded:
                self.active = None
                self.content.Visible = False
                self.push()
                return
            self.form.Close()
            return
        if self.active is t:
            self.select(self.tabs[min(i, len(self.tabs) - 1)].id)
        self.push()

    def set_fullscreen(self, on):
        if self.embedded:
            self.fs = on
            if on:
                self.content.Bounds = self.form.ClientRectangle
                self.content.BringToFront()
            elif getattr(self, "rect", None):
                self.content.Bounds = self.rect
            # (runs on the UI thread: never use the blocking evaluate_js here)
            self.main_wv.CoreWebView2.ExecuteScriptAsync(f"window.bw && bw.fullscreen({'true' if on else 'false'})")
            self.api.win_fullscreen(on)
            return
        f = self.form
        if on:
            self._prev = (f.FormBorderStyle, f.WindowState)
            self.chrome.Visible = False
            self.content.Padding = WinForms.Padding(0)
            f.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
            f.WindowState = WinForms.FormWindowState.Maximized
        else:
            self.chrome.Visible = True
            self.content.Padding = WinForms.Padding(0, self.bar_h, 0, 0)
            if hasattr(self, "_prev"):
                f.FormBorderStyle, f.WindowState = self._prev

    def set_theme(self, dark):
        self.dark = dark
        self.content.BackColor = self.bg_color()
        if self.embedded:
            for t in self.tabs:
                try:
                    t.core.Profile.PreferredColorScheme = (CoreWebView2PreferredColorScheme.Dark if dark
                                                           else CoreWebView2PreferredColorScheme.Light)
                except Exception:
                    pass
            return
        self.form.BackColor = self.bg_color()
        self._dark_titlebar()
        try:
            self.chrome.CoreWebView2.ExecuteScriptAsync(f"setTheme('{'dark' if dark else 'light'}')")
            for t in self.tabs:
                if t.core:
                    t.core.Profile.PreferredColorScheme = (CoreWebView2PreferredColorScheme.Dark if dark
                                                           else CoreWebView2PreferredColorScheme.Light)
        except Exception:
            pass

    def _closed(self, sender, e):
        for t in self.tabs:
            try:
                t.wv.Dispose()
            except Exception:
                pass
        self.tabs = []
        if self in BrowserWindow.instances:
            BrowserWindow.instances.remove(self)


def _force_foreground(hwnd):
    """Windows' focus-stealing guard blocks SetForegroundWindow from background threads.
    The usual fix: attach to the foreground thread's input and tap Alt, then activate."""
    u = ctypes.windll.user32
    try:
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None)
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        u.keybd_event(0x12, 0, 0, 0)        # Alt down
        u.keybd_event(0x12, 0, 2, 0)        # Alt up
        if fg_tid and fg_tid != me:
            u.AttachThreadInput(me, fg_tid, True)
        u.ShowWindow(hwnd, 9)               # SW_RESTORE
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        u.SetActiveWindow(hwnd)
        if fg_tid and fg_tid != me:
            u.AttachThreadInput(me, fg_tid, False)
    except Exception:
        pass


def bring_to_front(form):
    if form.WindowState == WinForms.FormWindowState.Minimized:
        form.WindowState = WinForms.FormWindowState.Normal
    form.TopMost = True
    form.Activate()
    form.BringToFront()
    _force_foreground(form.Handle.ToInt32())
    form.TopMost = False
    # WebView2 in the main window can grab focus back right after the click; repeat once shortly after
    t = WinForms.Timer()
    t.Interval = 350

    def again(s, e):
        t.Stop()
        t.Dispose()
        _force_foreground(form.Handle.ToInt32())
    t.Tick += again
    t.Start()


def open_window(api, url=None, login=False):
    same = [b for b in BrowserWindow.instances if b.login == login and not getattr(b, "embedded", False)]
    if same:
        b = same[-1]
        b.new_tab(url)
        bring_to_front(b.form)
        return b
    return BrowserWindow(api, url, login)


def embedded(api, url=None):
    b = next((x for x in BrowserWindow.instances if getattr(x, "embedded", False)), None)
    if b is None:
        b = BrowserWindow(api, None, embedded=True)
        b.new_tab(url)
        return b
    if url and b.active and b.active.url.startswith(b.base + "newtab"):
        b.active.navigate(b.resolve(url))
    else:
        b.new_tab(url)
    return b
