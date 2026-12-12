/* Downloader UI. Talks to app.py through window.pywebview.api */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const api = () => window.pywebview.api;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function icon(name, cls = "") {
  return `<svg class="ico ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ICONS.globe}</svg>`;
}
function hydrate(root = document) {
  $$("i[data-icon]", root).forEach((el) => { if (!el.firstChild) el.innerHTML = icon(el.dataset.icon); });
}

/* ------------------------------------------------------------------ formatting */
function fmtSize(b) {
  if (!b) return "";
  if (b >= 1073741824) return (b / 1073741824).toFixed(2) + " GB";
  return (b / 1048576).toFixed(b >= 104857600 ? 0 : 1) + " MB";
}
function fmtDur(s) {
  if (!s && s !== 0 || !isFinite(s)) return "0:00";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0");
}
function fmtNum(n) {
  if (!n && n !== 0) return "";
  const u = [[1e9, "B"], [1e6, "M"], [1e3, "K"]].find(([v]) => n >= v);
  return u ? (n / u[0]).toFixed(n / u[0] < 10 ? 1 : 0).replace(/\.0$/, "") + u[1] : String(n);
}
const fmtViews = (n) => (n || n === 0) ? fmtNum(n) + " views" : "";
function fmtDate(d) {
  if (!d || d.length !== 8) return "";
  return new Date(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8)).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
function avatar(name) {
  const n = (name || "?").trim();
  let h = 0;
  for (const c of n) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `<span class="avatar" style="background:hsl(${h} 62% 52%)">${esc(n[0] ? n[0].toUpperCase() : "?")}</span>`;
}

/* ------------------------------------------------------------------ sites (real logos in ui/logos) */
const SITES = [
  ["youtube", "YouTube", "https://www.youtube.com", "svg"], ["tiktok", "TikTok", "https://www.tiktok.com", "svg"],
  ["instagram", "Instagram", "https://www.instagram.com", "svg"], ["x", "X", "https://x.com", "svg"],
  ["facebook", "Facebook", "https://www.facebook.com/watch", "svg"], ["reddit", "Reddit", "https://www.reddit.com", "svg"],
  ["twitch", "Twitch", "https://www.twitch.tv", "svg"], ["kick", "Kick", "https://kick.com", "png"],
  ["vimeo", "Vimeo", "https://vimeo.com/watch", "svg"], ["soundcloud", "SoundCloud", "https://soundcloud.com/discover", "svg"],
  ["dailymotion", "Dailymotion", "https://www.dailymotion.com", "png"], ["bilibili", "Bilibili", "https://www.bilibili.com", "jpg"],
  ["pinterest", "Pinterest", "https://www.pinterest.com/videos", "svg"], ["linkedin", "LinkedIn", "https://www.linkedin.com", "svg"],
  ["threads", "Threads", "https://www.threads.net", "svg"], ["bluesky", "Bluesky", "https://bsky.app", "svg"],
  ["snapchat", "Snapchat", "https://www.snapchat.com/spotlight", "svg"], ["tumblr", "Tumblr", "https://www.tumblr.com", "svg"],
  ["rumble", "Rumble", "https://rumble.com", "png"], ["bandcamp", "Bandcamp", "https://bandcamp.com", "png"],
  ["mixcloud", "Mixcloud", "https://www.mixcloud.com", "png"], ["vk", "VK", "https://vk.com/video", "svg"],
  ["imgur", "Imgur", "https://imgur.com", "png"], ["ted", "TED", "https://www.ted.com/talks", "png"],
  ["archive", "Internet Archive", "https://archive.org/details/movies", "png"], ["streamable", "Streamable", "https://streamable.com", "png"],
  ["odysee", "Odysee", "https://odysee.com", "png"], ["niconico", "Niconico", "https://www.nicovideo.jp", "png"],
  ["9gag", "9GAG", "https://9gag.com", "png"], ["weibo", "Weibo", "https://weibo.com", "png"],
  ["telegram", "Telegram", "https://web.telegram.org", "svg"],
].map(([key, name, url, ext]) => ({ key, name, url, logo: `logos/${key}.${ext}`, full: ext !== "svg" }));
const EXTRACTOR_KEYS = { twitter: "x", archiveorg: "archive", nicovideo: "niconico", ninegag: "9gag", vkontakte: "vk" };
function siteOf(extractor, url = "") {
  const e = (extractor || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  for (const [k, v] of Object.entries(EXTRACTOR_KEYS)) if (e.startsWith(k)) return SITES.find((s) => s.key === v);
  const bySite = SITES.find((s) => e && e.startsWith(s.key));
  if (bySite) return bySite;
  const h = ((url.match(/^https?:\/\/([^/:]+)/) || [])[1] || "").toLowerCase();
  if (/(^|\.)(x|twitter)\.com$/.test(h)) return SITES.find((s) => s.key === "x");
  return SITES.find((s) => s.key !== "x" && new RegExp(`(^|\\.)${s.key}\\.[a-z.]+$`).test(h)) || null;
}
const siteLogo = (s, cls = "") => `<img src="${s.logo}" class="${s.full ? "full " : ""}${cls}" alt="">`;

const CHIPS = {
  youtube: ["Trending now", "Music", "Gaming", "Tech", "News", "Football", "Podcasts", "Trailers", "Comedy", "Cooking", "Science", "Cars", "Live"],
  soundcloud: ["Top hits", "Lo-fi beats", "Hip hop", "EDM", "Chill", "Afrobeats", "Rock", "DJ mixes", "Podcasts"],
};
const AUDIO_FORMATS = [["mp3", "MP3"], ["m4a", "M4A"], ["flac", "FLAC"], ["wav", "WAV"], ["opus", "Opus"], ["original", "Original"]];
const ENGINE_INFO = {
  "yt-dlp": ["Main engine · 1,800+ sites", "zap"], "gallery-dl": ["Images and posts on social sites", "image"],
  "Streamlink": ["Live streams (Twitch, Kick, YouTube Live)", "radio"], "lux": ["Fast Go engine for Asian sites", "gauge"],
  "you-get": ["Extra extractors", "layers"], "FFmpeg": ["Merges video + audio, pulls HLS/DASH", "film"],
  "aria2": ["Multi-connection downloads", "network"], "JS runtime": ["Unlocks top YouTube quality", "cpu"],
};

const state = {
  settings: {}, page: "home", cur: null, sel: null, source: "youtube", feedQuery: null, feedPage: 0, feedSeq: 0,
  feedItems: [], feedLoading: false, feedEnd: false, dlFilter: "all", dlView: localStorage.getItem("dlView") || "list",
  jobs: [], history: [], clip: null, player: null, watchUrl: null,
};

/* ------------------------------------------------------------------ toasts / sheets */
function toast(msg, kind = "ok", ms = 2600) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = icon(kind === "err" ? "circle-alert" : kind === "info" ? "sparkles" : "check") + `<span>${esc(msg)}</span>`;
  $("#toasts").appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 260); }, ms);
}
function sheet(html, wide = false) {
  const m = $("#modal");
  m.innerHTML = `<div class="sheet ${wide ? "wide" : ""}">${html}</div>`;
  m.hidden = false;
  return new Promise((resolve) => {
    const done = (v) => { m.hidden = true; m.innerHTML = ""; resolve(v); };
    m.onclick = (e) => { const b = e.target.closest("[data-r]"); if (b) done(b.dataset.r === "1"); else if (e.target === m) done(false); };
  });
}
const confirmSheet = (title, text, ok) => sheet(`<img class="logo" src="logo.png" alt=""><h3>${esc(title)}</h3><p>${esc(text)}</p>
  <div class="acts"><button class="btn ghost" data-r="0">Cancel</button><button class="btn primary" data-r="1">${esc(ok)}</button></div>`);

/* ------------------------------------------------------------------ theme */
function isDark(t) { return t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches); }
function applyTheme(t) {
  document.documentElement.dataset.theme = isDark(t) ? "dark" : "light";
  localStorage.setItem("theme", t);
  $("#themeQuick").innerHTML = icon(isDark(t) ? "sun" : "moon");
  $$("#setTheme button").forEach((b) => b.classList.toggle("active", b.dataset.v === t));
}
async function setTheme(t) { applyTheme(t); await save({ theme: t }); }
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if ((state.settings.theme || "system") === "system") applyTheme("system"); });

/* ------------------------------------------------------------------ sidebar */
function setSidebar(collapsed) {
  document.documentElement.classList.toggle("sb-collapsed", collapsed);
  localStorage.setItem("sidebar", collapsed ? "collapsed" : "open");
  $("#sbToggle").innerHTML = icon(collapsed ? "panel-left" : "panel-left-close");
  $("#sbToggle").title = collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)";
}
const toggleSidebar = () => setSidebar(!document.documentElement.classList.contains("sb-collapsed"));
function setupSidebarTips() {
  let tip;
  $$(".nav-item, .folder-card").forEach((n) => {
    n.addEventListener("mouseenter", () => {
      if (!document.documentElement.classList.contains("sb-collapsed")) return;
      tip = document.createElement("div");
      tip.className = "tip";
      tip.textContent = n.dataset.tip || "Download folder";
      document.body.appendChild(tip);
      const b = n.getBoundingClientRect();
      tip.style.left = b.right + 12 + "px";
      tip.style.top = b.top + b.height / 2 - tip.offsetHeight / 2 + "px";
    });
    n.addEventListener("mouseleave", () => { if (tip) tip.remove(); tip = null; });
  });
}

/* ------------------------------------------------------------------ navigation */
const TITLES = { home: "Download", feed: "Feed", browser: "Private Browser", downloads: "Downloads", settings: "Settings" };
const pageScroll = {};
function go(page) {
  if (page !== "feed" && state.player) state.player.pause();
  const prev = $("#page-" + state.page);
  if (prev) pageScroll[state.page] = prev.scrollTop;   // hidden pages lose their scroll position, keep it
  state.page = page;
  $$(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.page === page));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  const cur = $("#page-" + page);
  if (cur && pageScroll[page]) cur.scrollTop = pageScroll[page];
  $("#tbTitle").textContent = TITLES[page] + " — Downloader";
  if (page === "feed" && state.feedQuery === null) initFeed();
  if (page === "downloads") renderDownloads();
  if (page === "settings") renderEngines();
}

/* ------------------------------------------------------------------ title bar, menus */
const MENUS = {
  file: [
    ["New download", "Ctrl+N", "plus", () => { go("home"); $("#urlInput").value = ""; $("#result").innerHTML = ""; state.cur = null; renderRecent(true); $("#urlInput").focus(); }],
    ["Paste link and get", "Ctrl+Shift+V", "clipboard-paste", () => pasteAndGo()],
    ["Import links from file…", "Ctrl+O", "file-text", () => importLinks()],
    "-",
    ["Open download folder", "Ctrl+Shift+O", "folder-open", () => api().open_folder()],
    ["Change download folder…", "", "folder-open", () => pickFolder()],
    "-",
    ["New private browser window", "Ctrl+T", "shield-check", () => openBrowser()],
    "-",
    ["Exit", "Alt+F4", "power", () => quit()],
  ],
  edit: [
    ["Paste", "Ctrl+V", "clipboard-paste", () => pasteAndGo(false)],
    ["Copy current link", "", "copy", () => { const u = state.cur && state.cur.url; if (u) { navigator.clipboard.writeText(u); toast("Link copied"); } }, () => !!state.cur],
    ["Clear link", "Esc", "x", () => { $("#urlInput").value = ""; }],
    "-",
    ["Settings", "Ctrl+,", "settings", () => go("settings")],
  ],
  view: [
    ["Light", "", "sun", () => setTheme("light"), null, () => state.settings.theme === "light"],
    ["Dark", "", "moon", () => setTheme("dark"), null, () => state.settings.theme === "dark"],
    ["Match Windows", "", "monitor", () => setTheme("system"), null, () => (state.settings.theme || "system") === "system"],
    "-",
    ["Toggle sidebar", "Ctrl+B", "panel-left", () => toggleSidebar()],
    ["Downloads as list", "", "list", () => setDlView("list"), null, () => state.dlView === "list"],
    ["Downloads as grid", "", "layout-grid", () => setDlView("grid"), null, () => state.dlView === "grid"],
    "-",
    ["Zoom in", "Ctrl++", "plus", () => zoom(0.1)],
    ["Zoom out", "Ctrl+-", "minus", () => zoom(-0.1)],
    ["Actual size", "Ctrl+0", "square", () => zoom(0)],
    "-",
    ["Full screen", "F11", "maximize", () => api().win_toggle_max()],
  ],
  go: [
    ["Download", "Ctrl+1", "arrow-down-to-line", () => go("home")],
    ["Feed", "Ctrl+2", "flame", () => go("feed")],
    ["Music", "Ctrl+3", "music", () => go("music")],
    ["Player", "Ctrl+4", "square-play", () => go("library")],
    ["Private Browser", "Ctrl+5", "shield-check", () => go("browser")],
    ["Downloads", "Ctrl+6", "list-video", () => go("downloads")],
    ["Settings", "Ctrl+7", "settings", () => go("settings")],
  ],
  downloads: [
    ["Stop all", "", "x", async () => { await api().cancel_all(); pollJobs(); toast("Stopped all downloads"); }, () => activeCount() > 0],
    ["Retry failed", "", "rotate-cw", async () => { const r = await api().retry_failed(); pollJobs(); toast(r.length ? `Retrying ${r.length}` : "Nothing to retry"); }],
    ["Clear finished", "", "trash-2", () => clearFinished()],
    "-",
    ["Open download folder", "", "folder-open", () => api().open_folder()],
  ],
  help: [
    ["Supported sites", "", "globe", () => showSites()],
    ["Keyboard shortcuts", "Ctrl+/", "keyboard", () => showShortcuts()],
    ["Engines and versions", "", "cpu", () => go("settings")],
    "-",
    ["About Downloader", "", "info", () => showAbout()],
  ],
};
let openMenu = null;
function showMenu(name, btn) {
  const pop = $("#menuPop");
  if (openMenu === name) { closeMenu(); return; }
  openMenu = name;
  $$(".menubar button").forEach((b) => b.classList.toggle("open", b === btn));
  pop.innerHTML = MENUS[name].map((it, i) => {
    if (it === "-") return `<div class="msep"></div>`;
    const [label, kbd, ico, , enabled, checked] = it;
    const dis = enabled && !enabled();
    const chk = checked ? (checked() ? icon("check") : "") : null;
    return `<button class="mi" data-i="${i}" ${dis ? "disabled" : ""}>${chk !== null ? `<span class="chk">${chk}</span>` : icon(ico)}<span class="lbl">${esc(label)}</span><span class="kbd">${esc(kbd)}</span></button>`;
  }).join("");
  const b = btn.getBoundingClientRect();
  pop.style.left = b.left + "px";
  pop.style.top = b.bottom + 4 + "px";
  pop.hidden = false;
  pop.onclick = (e) => { const m = e.target.closest(".mi"); if (m && !m.disabled) { closeMenu(); MENUS[name][+m.dataset.i][3](); } };
}
function closeMenu() { openMenu = null; $("#menuPop").hidden = true; $$(".menubar button").forEach((b) => b.classList.remove("open")); }

let zoomLevel = +(localStorage.getItem("zoom") || 1);
function zoom(d) { zoomLevel = d === 0 ? 1 : Math.min(1.5, Math.max(0.7, +(zoomLevel + d).toFixed(2))); document.body.style.zoom = zoomLevel; localStorage.setItem("zoom", zoomLevel); }

function setupChrome() {
  $$(".cap").forEach((b) => b.addEventListener("click", async (e) => {
    e.stopPropagation();
    const a = b.dataset.action;
    if (a === "min") api().win_minimize();
    else if (a === "max") updateMaxIcon(await api().win_toggle_max());
    else quit();
  }));
  $$(".menubar button").forEach((b) => {
    b.addEventListener("mousedown", (e) => e.stopPropagation());
    b.addEventListener("click", () => showMenu(b.dataset.menu, b));
    b.addEventListener("mouseenter", () => { if (openMenu && openMenu !== b.dataset.menu) showMenu(b.dataset.menu, b); });
  });
  document.addEventListener("mousedown", (e) => {
    if (openMenu && !e.target.closest("#menuPop")) closeMenu();
    if (e.button !== 0) return;
    const rz = e.target.closest(".rz");
    if (rz) { e.preventDefault(); api().win_drag(rz.dataset.edge); return; }
    if (e.target.closest(".drag") && !e.target.closest("button, a, input, select") && e.detail === 1) api().win_drag("caption");
  });
  document.addEventListener("dblclick", async (e) => {
    if (e.target.closest(".drag") && !e.target.closest("button, a, input, select")) updateMaxIcon(await api().win_toggle_max());
  });
  $("#themeQuick").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  $("#sbToggle").addEventListener("click", toggleSidebar);
  window.addEventListener("blur", () => document.body.classList.add("blurred"));
  window.addEventListener("focus", () => { document.body.classList.remove("blurred"); checkClipboard(); });
  window.addEventListener("resize", async () => { clearTimeout(window._rs); window._rs = setTimeout(async () => updateMaxIcon(await api().win_is_max()), 150); });
  document.addEventListener("keydown", onKey);
  // HTML full screen (player) also makes the window cover the whole monitor, taskbar included
  document.addEventListener("fullscreenchange", () => api().win_fullscreen(!!document.fullscreenElement));
  document.addEventListener("dragover", (e) => e.preventDefault());
  document.addEventListener("drop", (e) => {
    e.preventDefault();
    const t = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain");
    if (t) { go("home"); $("#urlInput").value = t.trim(); analyze(t.trim()); }
  });
}
function updateMaxIcon(max) {
  document.body.classList.toggle("maximized", !!max);
  $("#capMax").innerHTML = max
    ? `<svg viewBox="0 0 10 10"><rect x=".5" y="2.5" width="7" height="7" rx="1"/><path d="M2.5 2.5V1.5a1 1 0 0 1 1-1h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-1"/></svg>`
    : `<svg viewBox="0 0 10 10"><rect x=".5" y=".5" width="9" height="9" rx="1"/></svg>`;
  $("#capMax").title = max ? "Restore down" : "Maximise";
}
function onKey(e) {
  const k = e.key.toLowerCase(), c = e.ctrlKey || e.metaKey;
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (e.key === "Escape") { if (!$("#modal").hidden) $("#modal").click(); else if (openMenu) closeMenu(); return; }
  if (e.altKey && !c && ["f", "e", "v", "g", "d", "h"].includes(k)) {
    const map = { f: "file", e: "edit", v: "view", g: "go", d: "downloads", h: "help" };
    e.preventDefault(); showMenu(map[k], $(`[data-menu="${map[k]}"]`)); return;
  }
  if (!c) { if (e.key === "F11") { e.preventDefault(); api().win_toggle_max().then(updateMaxIcon); } return; }
  if (k >= "1" && k <= "7") { e.preventDefault(); go(["home", "feed", "music", "library", "browser", "downloads", "settings"][+k - 1]); }
  else if (k === "b") { e.preventDefault(); toggleSidebar(); }
  else if (k === "p") { e.preventDefault(); go("library"); $("#openMediaBtn").click(); }
  else if (k === "n") { e.preventDefault(); MENUS.file[0][3](); }
  else if (k === "o" && e.shiftKey) { e.preventDefault(); api().open_folder(); }
  else if (k === "o") { e.preventDefault(); importLinks(); }
  else if (k === "t") { e.preventDefault(); openBrowser(); }
  else if (k === ",") { e.preventDefault(); go("settings"); }
  else if (k === "/") { e.preventDefault(); showShortcuts(); }
  else if (k === "=" || k === "+") { e.preventDefault(); zoom(0.1); }
  else if (k === "-") { e.preventDefault(); zoom(-0.1); }
  else if (k === "0") { e.preventDefault(); zoom(0); }
  else if (k === "v" && e.shiftKey) { e.preventDefault(); pasteAndGo(); }
  else if (k === "v" && !typing && state.page === "home") $("#urlInput").focus();
}
const activeCount = () => state.jobs.filter((j) => ["queued", "downloading", "processing"].includes(j.status)).length;
async function quit() {
  const n = activeCount();
  if (!n || await confirmSheet("Quit Downloader?", `${n} download${n > 1 ? "s are" : " is"} still running. Quitting stops ${n > 1 ? "them" : "it"}. You can resume later.`, "Quit")) api().win_close();
}
async function pasteAndGo(goNow = true) {
  const u = await api().read_clipboard();
  if (!u) { toast("No link on the clipboard", "err"); return; }
  go("home"); $("#urlInput").value = u;
  if (goNow) analyze(u);
}
async function importLinks() {
  const urls = await api().import_links();
  if (!urls.length) return;
  if (await confirmSheet(`Download ${urls.length} link${urls.length > 1 ? "s" : ""}?`, "Each one downloads in the best quality with your default settings.", "Download all")) {
    await api().download_many(urls.map((u) => ({ url: u, kind: "video", label: "Best" })));
    toast(`Added ${urls.length} downloads`); pollJobs(); go("downloads");
  }
}
async function pickFolder() { const f = await api().pick_folder(); if (f) applySettings(await api().get_settings()); }
async function showSites() {
  const list = await api().supported_sites();
  sheet(`<h3>${list.length.toLocaleString()} supported sites</h3><p>Built into yt-dlp. gallery-dl, Streamlink, lux, you-get and the direct stream catcher add even more.</p>
    <div class="site-list">${list.map((n) => `<div>${esc(n)}</div>`).join("")}</div><div class="acts"><button class="btn primary" data-r="1">Done</button></div>`, true);
}
function showShortcuts() {
  const rows = [["Paste link and get", "Ctrl+Shift+V"], ["New download", "Ctrl+N"], ["Import links from file", "Ctrl+O"], ["Private browser", "Ctrl+T"],
    ["Toggle sidebar", "Ctrl+B"], ["Pages", "Ctrl+1 … 5"], ["Settings", "Ctrl+,"], ["Zoom", "Ctrl + / − / 0"], ["Menus", "Alt+F, Alt+V …"],
    ["Player: play / pause", "Space or K"], ["Player: seek", "J / L, ← / →"], ["Player: full screen", "F"], ["Player: mute", "M"]];
  sheet(`<h3>Keyboard shortcuts</h3><div class="kbd-list">${rows.map(([a, b]) => `<span>${a}</span><kbd>${b}</kbd>`).join("")}</div>
    <div class="acts"><button class="btn primary" data-r="1">Done</button></div>`, true);
}
async function showAbout() {
  const info = await api().engines_info();
  sheet(`<img class="logo" src="logo.png" alt=""><h3>Downloader</h3><p>Downloads video and audio from 1,800+ sites in the best quality available.<br>
    Engines: ${Object.entries(info.versions).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
    <div class="acts"><button class="btn primary" data-r="1">OK</button></div>`);
}

/* ================================================================== HOME */
function setupHome() {
  $("#platformRow").innerHTML = SITES.slice(0, 12).map((s) => `<span class="plat" title="${s.name}"><img src="${s.logo}" alt=""></span>`).join("")
    + `<span class="plat-more">+ 1,800 more</span>`;
  $("#urlForm").addEventListener("submit", (e) => { e.preventDefault(); analyze($("#urlInput").value); });
  $("#pasteBtn").addEventListener("click", () => pasteAndGo());
  $("#urlInput").addEventListener("paste", () => setTimeout(() => {
    const v = $("#urlInput").value.trim();
    if (/^https?:\/\//.test(v)) analyze(v);
  }, 0));
  $("#clipUse").addEventListener("click", () => { $("#clipBanner").hidden = true; $("#urlInput").value = state.clip; analyze(state.clip); });
  $("#clipDismiss").addEventListener("click", () => { $("#clipBanner").hidden = true; });
  $$("[data-goto]").forEach((a) => a.addEventListener("click", () => go(a.dataset.goto)));
}

async function checkClipboard() {
  if (!window.pywebview || !state.settings.clipboard_watch) return;
  const u = await api().clipboard();
  if (!u || u === $("#urlInput").value.trim() || (state.cur && state.cur.url === u)) return;
  state.clip = u;
  $("#clipUrl").textContent = u;
  $("#clipBanner").hidden = false;
}

async function analyze(url) {
  url = (url || "").trim();
  if (!url) { $("#urlInput").focus(); return; }
  go("home");
  if (state.homePlayer) { state.homePlayer.destroy(); state.homePlayer = null; }
  $("#clipBanner").hidden = true;
  const btn = $("#analyzeBtn");
  btn.disabled = true;
  btn.innerHTML = `${icon("loader-circle", "spin")}<span>Looking…</span>`;
  $("#result").innerHTML = skeletonCard();
  $("#recentWrap").hidden = true;
  let r;
  try { r = await api().analyze(url); } catch (e) { r = { ok: false, error: String(e) }; }
  btn.disabled = false;
  btn.innerHTML = `<span>Get video</span>${icon("arrow-right")}`;
  if (!r.ok) {
    state.cur = null;
    $("#result").innerHTML = `<div class="card error-card"><div class="e-ico">${icon(r.blocked ? "ban" : "circle-alert")}</div>
      <div><h4>${r.blocked ? "Blocked by Safety settings" : "Couldn't load that link"}</h4><p>${esc(friendlyError(r.error))}</p>
      ${r.tried ? `<div class="tried">${[...new Set(r.tried)].map((t) => `<span>✕ ${esc(t)}</span>`).join("")}</div>` : ""}</div></div>`;
    renderRecent(true);
    return;
  }
  state.cur = r;
  if (r.type === "playlist") renderPlaylist(r);
  else if (r.type === "generic") renderGeneric(r);
  else renderMedia(r);
}

function friendlyError(e) {
  e = e || "Unknown error";
  if (/not a bot|Sign in to confirm/i.test(e) && document.querySelector("#torPill") && !document.querySelector("#torPill").hidden)
    return "YouTube is blocking the Tor exit servers right now. Try again in a minute, or sign in once in Settings \u203a Accounts so YouTube trusts the connection.";
  if (/not a bot|Sign in to confirm/i.test(e)) return "YouTube wants you signed in for this video. Sign in once in Settings \u203a Accounts and try again.";
  if (/timed out|Connection|getaddrinfo|Failed to perform/i.test(e)) return "The site didn't respond. It may be down or blocked on your network. A proxy or VPN in Settings › Network can help.  (" + e.slice(0, 160) + ")";
  if (/logged-in|login|sign in|cookies/i.test(e)) return e + "  →  Turn on “Use browser login” in Settings › Network and pick a browser you're signed in with.";
  if (/Unsupported URL/i.test(e)) return "None of the engines could find a video at that link.";
  if (/DRM/i.test(e)) return "This video is DRM-protected, so it can't be downloaded.";
  return e;
}

function skeletonCard() {
  return `<div class="card media"><div class="media-left"><div class="thumbbox skel"></div>
    <div class="meta"><div class="skel" style="height:20px;width:80%"></div><div class="skel" style="height:14px;width:45%;margin-top:12px"></div></div></div>
    <div class="media-right"><div class="skel" style="height:30px;width:60%"></div>
    ${Array.from({ length: 5 }, () => `<div class="skel" style="height:52px;margin-top:8px;border-radius:12px"></div>`).join("")}</div></div>`;
}

function metaLine(r) {
  const site = siteOf(r.extractor, r.url);
  return `<div class="meta-line">
    ${site ? `<span class="site-tag"><img src="${site.logo}" alt="">${site.name}</span>` : r.extractor ? `<span class="site-tag">${icon("globe")}${esc(r.extractor)}</span>` : ""}
    ${r.uploader ? `<span class="who">${esc(r.uploader)}</span>` : ""}
    ${r.views ? `<span>${icon("eye")}${fmtViews(r.views)}</span>` : ""}
    ${r.date ? `<span>${icon("clock")}${fmtDate(r.date)}</span>` : ""}
    ${r.engine && r.engine !== "yt-dlp" ? `<span class="eng-tag">${icon("cpu")}${esc(r.engine)}</span>` : ""}
  </div>`;
}

/* ---------- single video ---------- */
function renderMedia(r) {
  const s = state.settings;
  state.sel = { tab: r.video.length ? "video" : "audio", v: "best", a: "best", afmt: s.audio_format || "mp3", container: s.container || "mp4" };
  const canPlay = r.preview && r.preview.qualities && r.preview.qualities.length;
  $("#result").innerHTML = `
    <div class="card media">
      <div class="media-left">
        <div class="thumbbox" id="thumbbox">
          ${r.thumb ? `<img src="${esc(r.thumb)}" alt="" referrerpolicy="no-referrer" onerror="this.style.opacity=0">` : ""}
          ${canPlay ? `<button class="play" id="playBtn" title="Watch ad-free">${icon("play")}</button>` : `<div class="no-preview">Preview isn't available for this site</div>`}
          ${r.live ? `<span class="dur pill-dark" style="background:var(--accent)">LIVE</span>` : r.duration ? `<span class="dur pill-dark">${fmtDur(r.duration)}</span>` : ""}
        </div>
        <div class="meta"><h2>${esc(r.title)}</h2>${metaLine(r)}</div>
      </div>
      <div class="media-right">
        <div class="opt-head">
          <div class="segmented" id="tabSeg">
            <button data-v="video" ${r.video.length ? "" : "disabled"}>${icon("film")}Video</button>
            <button data-v="audio">${icon("music")}Audio</button>
          </div>
          <div id="optExtra"></div>
        </div>
        <div id="optBody"></div>
        <div class="dl-footer">
          <div class="dl-summary"><span id="selDesc"></span><span>Size <b id="selSize">—</b></span></div>
          <button class="btn primary lg block" id="dlBtn">${icon("download")}<span>Download</span></button>
        </div>
      </div>
    </div>`;
  if (canPlay) $("#playBtn").addEventListener("click", () => {
    const box = $("#thumbbox");
    box.className = ""; box.innerHTML = "";
    state.homePlayer = new SyncPlayer(box, { qualities: r.preview.qualities, poster: r.thumb, preferred: state.settings.player_quality || 1080 });
    state.homePlayer.play();
  });
  $$("#tabSeg button").forEach((b) => b.addEventListener("click", () => { if (!b.disabled) { state.sel.tab = b.dataset.v; renderOptions(); } }));
  $("#dlBtn").addEventListener("click", () => downloadCurrent());
  renderOptions();
}

function renderOptions() {
  const r = state.cur, sel = state.sel;
  $$("#tabSeg button").forEach((b) => b.classList.toggle("active", b.dataset.v === sel.tab));
  const body = $("#optBody"), extra = $("#optExtra");
  if (sel.tab === "video") {
    extra.innerHTML = `<div class="segmented sm" id="contSeg">${["mp4", "mkv"].map((c) => `<button data-v="${c}" class="${sel.container === c ? "active" : ""}">${c.toUpperCase()}</button>`).join("")}</div>`;
    $$("#contSeg button").forEach((b) => b.addEventListener("click", () => { sel.container = b.dataset.v; renderOptions(); }));
    const top = r.video[0];
    const rows = [`<div class="opt ${sel.v === "best" ? "sel" : ""}" data-id="best"><span class="radio"></span>
        <div class="opt-main"><div class="opt-name">Best available <span class="tag red">AUTO</span></div>
        <div class="opt-sub">${top ? `${top.label} · ${top.codec}${top.hdr ? " · HDR" : ""} · always the top stream` : "Highest quality the site offers"}</div></div>
        <span class="opt-size">${top ? fmtSize(top.size) : ""}</span></div>`];
    r.video.forEach((v) => rows.push(`<div class="opt ${sel.v === v.id ? "sel" : ""}" data-id="${esc(v.id)}"><span class="radio"></span>
        <div class="opt-main"><div class="opt-name">${esc(v.label)} <span class="tag ${v.height >= 2160 ? "gold" : v.height >= 1080 ? "soft" : ""}">${v.quality}</span>${v.hdr ? `<span class="tag gold">HDR</span>` : ""}</div>
        <div class="opt-sub">${[v.width && v.height ? `${v.width}×${v.height}` : "", v.codec, v.fps ? v.fps + " fps" : ""].filter(Boolean).join(" · ")}</div></div>
        <span class="opt-size">${fmtSize(v.size)}</span></div>`));
    body.innerHTML = `<div class="opt-list">${rows.join("")}</div>`;
    $$(".opt", body).forEach((o) => o.addEventListener("click", () => { sel.v = o.dataset.id; renderOptions(); }));
  } else {
    extra.innerHTML = "";
    const rows = [`<div class="opt ${sel.a === "best" ? "sel" : ""}" data-id="best"><span class="radio"></span>
        <div class="opt-main"><div class="opt-name">Best audio <span class="tag red">AUTO</span></div><div class="opt-sub">${r.audio[0] ? esc(r.audio[0].label) : "Highest bitrate available"}</div></div>
        <span class="opt-size">${r.audio[0] ? fmtSize(r.audio[0].size) : ""}</span></div>`];
    r.audio.forEach((a) => rows.push(`<div class="opt ${sel.a === a.id ? "sel" : ""}" data-id="${esc(a.id)}"><span class="radio"></span>
        <div class="opt-main"><div class="opt-name">${esc(a.label)}</div><div class="opt-sub">${esc(a.ext || "")}${a.lang ? " · " + esc(a.lang) : ""}</div></div>
        <span class="opt-size">${fmtSize(a.size)}</span></div>`));
    body.innerHTML = `<div class="opt-title" style="margin-bottom:8px">Save as</div>
      <div class="audio-formats">${AUDIO_FORMATS.map(([k, n]) => `<button class="chip-sm ${sel.afmt === k ? "active" : ""}" data-f="${k}">${n}</button>`).join("")}</div>
      <div class="opt-list" style="max-height:260px">${rows.join("")}</div>`;
    $$(".chip-sm", body).forEach((c) => c.addEventListener("click", () => { sel.afmt = c.dataset.f; renderOptions(); }));
    $$(".opt", body).forEach((o) => o.addEventListener("click", () => { sel.a = o.dataset.id; renderOptions(); }));
  }
  updateSummary();
}

function updateSummary() {
  const r = state.cur, sel = state.sel;
  let desc, size;
  if (sel.tab === "video") {
    const v = sel.v === "best" ? r.video[0] : r.video.find((x) => x.id === sel.v);
    desc = v ? `${v.label} · ${v.codec} → ${sel.container.toUpperCase()}` : `Best → ${sel.container.toUpperCase()}`;
    size = v ? v.size : 0;
  } else {
    const a = sel.a === "best" ? r.audio[0] : r.audio.find((x) => x.id === sel.a);
    desc = `${a ? a.label : "Best audio"} → ${AUDIO_FORMATS.find(([k]) => k === sel.afmt)[1]}`;
    size = a ? a.size : 0;
    if (r.duration) size = { wav: r.duration * 176400, flac: r.duration * 100000, mp3: r.duration * 40000 }[sel.afmt] || size;
  }
  $("#selDesc").textContent = desc;
  $("#selSize").textContent = size ? "≈ " + fmtSize(size) : "—";
}

async function downloadCurrent() {
  const r = state.cur, sel = state.sel;
  const base = { url: r.url, title: r.title, thumb: r.thumb, uploader: r.uploader, engine: "yt-dlp" };
  let p;
  if (sel.tab === "video") {
    const v = sel.v === "best" ? null : r.video.find((x) => x.id === sel.v);
    p = { ...base, kind: "video", vfmt: v ? v.id : null, vhas_audio: v ? v.has_audio : false, max_height: 0, container: sel.container,
          label: `${(v || r.video[0] || { label: "Best" }).label} · ${sel.container.toUpperCase()}` };
  } else {
    p = { ...base, kind: "audio", afmt: sel.a === "best" ? null : sel.a, audio_format: sel.afmt, label: AUDIO_FORMATS.find(([k]) => k === sel.afmt)[1] };
  }
  await startDownload(p, $("#dlBtn"));
}

async function startDownload(p, btn) {
  const id = await api().download(p);
  if (!id) return;
  if (btn) {
    const old = btn.innerHTML;
    btn.innerHTML = `${icon("check")}<span>Added to downloads</span>`;
    setTimeout(() => { if (document.body.contains(btn)) btn.innerHTML = old; }, 1800);
  }
  toast(`Downloading “${(p.title || "").slice(0, 48)}${(p.title || "").length > 48 ? "…" : ""}”`);
  pollJobs();
}

/* ---------- generic (fallback engines) ---------- */
function renderGeneric(r) {
  let sel = (r.options.find((o) => o.auto) || r.options[0] || {}).id;
  const ENG = { streamlink: "Streamlink records the live stream until you press stop.", lux: "Downloaded with lux.", "gallery-dl": "gallery-dl saves every file in the post.",
                "you-get": "Downloaded with you-get.", direct: "Found these streams on the page. They're downloaded with FFmpeg / aria2." };
  $("#result").innerHTML = `
    <div class="card media">
      <div class="media-left">
        <div class="thumbbox ${r.thumb ? "" : "generic"}">${r.thumb ? `<img src="${esc(r.thumb)}" alt="" referrerpolicy="no-referrer">` : `<div class="gico">${icon(r.live ? "radio" : "file-video")}</div>`}
          ${r.live ? `<span class="dur pill-dark" style="background:var(--accent)">LIVE</span>` : ""}</div>
        <div class="meta"><h2>${esc(r.title)}</h2>${metaLine(r)}<p class="muted" style="margin-top:10px;font-size:12.5px">${esc(ENG[r.engine] || "")}</p></div>
      </div>
      <div class="media-right">
        <div class="opt-head"><div class="opt-title">Choose what to save</div></div>
        <div class="opt-list" id="genList"></div>
        <div class="dl-footer"><button class="btn primary lg block" id="dlBtn">${icon(r.live ? "radio" : "download")}<span>${r.live ? "Start recording" : "Download"}</span></button></div>
      </div>
    </div>`;
  const draw = () => {
    $("#genList").innerHTML = r.options.map((o) => `<div class="opt ${o.id === sel ? "sel" : ""}" data-id="${esc(o.id)}"><span class="radio"></span>
      <div class="opt-main"><div class="opt-name">${esc(o.label)} ${o.auto ? `<span class="tag red">AUTO</span>` : ""}</div><div class="opt-sub">${esc(o.sub || "")}</div></div>
      <span class="opt-size">${fmtSize(o.size)}</span></div>`).join("");
    $$("#genList .opt").forEach((el) => el.addEventListener("click", () => { sel = el.dataset.id; draw(); }));
  };
  draw();
  $("#dlBtn").addEventListener("click", () => {
    const o = r.options.find((x) => x.id === sel) || {};
    startDownload({ url: r.url, title: r.title, thumb: r.thumb, uploader: r.uploader, engine: r.engine, opt: sel, kind: o.kind || "video",
                    referer: r.extra && r.extra.referer, label: `${o.label || ""} · ${r.engine}` }, $("#dlBtn"));
  });
}

/* ---------- playlist ---------- */
function renderPlaylist(r) {
  const picked = new Set(r.entries.map((_, i) => i));
  const q = String(state.settings.max_height || 0);
  $("#result").innerHTML = `
    <div class="card" style="animation:pop .4s var(--spring)">
      <div class="pl-head">${r.thumb ? `<img src="${esc(r.thumb)}" alt="" referrerpolicy="no-referrer">` : ""}
        <div><h2>${esc(r.title)}</h2>${metaLine({ ...r, views: 0 })}<div class="meta-line"><span>${icon("list-video")}${r.entries.length} items</span></div></div></div>
      <div class="pl-tools"><span class="check on" id="plAll">${icon("check")}</span><span style="font-weight:600">Select all</span><div class="spacer"></div>
        <div class="select"><select id="plQ">
          <option value="v0">Video · Best</option><option value="v2160">Video · 4K</option><option value="v1440">Video · 1440p</option>
          <option value="v1080">Video · 1080p</option><option value="v720">Video · 720p</option><option value="v480">Video · 480p</option>
          <option value="a">Audio only · ${esc((state.settings.audio_format || "mp3").toUpperCase())}</option></select>${icon("chevron-down")}</div></div>
      <div class="pl-list">${r.entries.map((e, i) => `<div class="pl-item" data-i="${i}"><span class="check on">${icon("check")}</span><span class="n">${i + 1}</span>
          ${e.thumb ? `<img src="${esc(e.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}<span class="t">${esc(e.title)}</span><span class="d">${e.duration ? fmtDur(e.duration) : ""}</span></div>`).join("")}</div>
      <div class="pl-foot"><span class="muted" id="plCount"></span><button class="btn primary" id="plDl">${icon("download")}<span>Download selected</span></button></div>
    </div>`;
  $("#plQ").value = "v" + (["0", "2160", "1440", "1080", "720", "480"].includes(q) ? q : "0");
  const sync = () => {
    $$(".pl-item").forEach((el) => $(".check", el).classList.toggle("on", picked.has(+el.dataset.i)));
    $("#plAll").classList.toggle("on", picked.size === r.entries.length);
    $("#plCount").textContent = `${picked.size} of ${r.entries.length} selected`;
    $("#plDl").disabled = !picked.size;
  };
  $$(".pl-item").forEach((el) => el.addEventListener("click", () => { const i = +el.dataset.i; picked.has(i) ? picked.delete(i) : picked.add(i); sync(); }));
  $("#plAll").addEventListener("click", () => { if (picked.size === r.entries.length) picked.clear(); else r.entries.forEach((_, i) => picked.add(i)); sync(); });
  $("#plDl").addEventListener("click", async () => {
    const qv = $("#plQ").value, s = state.settings;
    const items = [...picked].sort((a, b) => a - b).map((i) => r.entries[i]).filter((e) => e.url).map((e) => qv === "a"
      ? { url: e.url, title: e.title, thumb: e.thumb, uploader: e.uploader, kind: "audio", label: (s.audio_format || "mp3").toUpperCase() }
      : { url: e.url, title: e.title, thumb: e.thumb, uploader: e.uploader, kind: "video", max_height: +qv.slice(1),
          label: (qv === "v0" ? "Best" : qv.slice(1) + "p") + " · " + (s.container || "mp4").toUpperCase() });
    await api().download_many(items);
    toast(`Added ${items.length} downloads`); pollJobs(); go("downloads");
  });
  sync();
}

async function quickDownload(item, kind) {
  const s = state.settings;
  await startDownload(kind === "audio"
    ? { url: item.url, title: item.title, thumb: item.thumb, uploader: item.uploader, kind: "audio", label: (s.audio_format || "mp3").toUpperCase() }
    : { url: item.url, title: item.title, thumb: item.thumb, uploader: item.uploader, kind: "video", label: (s.max_height ? s.max_height + "p" : "Best") + " · " + (s.container || "mp4").toUpperCase() });
}

/* ================================================================== FEED */
function setupFeed() {
  $("#searchForm").addEventListener("submit", (e) => { e.preventDefault(); const q = $("#searchInput").value.trim(); if (!q) return; if (/^https?:\/\//.test(q)) { openWatch({ url: q }); return; } closeWatch(); loadFeed(q, true); });
  $$("#sourceSeg button").forEach((b) => b.addEventListener("click", () => {
    state.source = b.dataset.v;
    $$("#sourceSeg button").forEach((x) => x.classList.toggle("active", x === b));
    $("#searchInput").placeholder = state.source === "youtube" ? "Search YouTube, no ads, no tracking" : "Search SoundCloud";
    closeWatch(); initFeed();
  }));
  const page = $("#page-feed");
  page.addEventListener("scroll", () => {
    if ($("#watchView").hidden && !state.feedLoading && !state.feedEnd && page.scrollTop + page.clientHeight > page.scrollHeight - 600) loadMore();
  }, { passive: true });
}

async function initFeed() {
  const personal = state.source === "youtube" ? await api().suggestions() : [];
  const chips = [...personal.map((c) => ({ ...c, personal: true })), ...CHIPS[state.source].map((c) => ({ label: c, query: c }))];
  $("#chips").innerHTML = chips.map((c, i) => `<button class="chip ${c.personal ? "personal" : ""}" data-q="${esc(c.query)}">${c.personal ? icon("sparkles") : i === personal.length ? icon("flame") : ""}${esc(c.label)}</button>`).join("");
  $$("#chips .chip").forEach((c) => c.addEventListener("click", () => { closeWatch(); loadFeed(c.dataset.q); }));
  // restore the last feed instantly (it used to reload from scratch every start)
  try {
    const saved = JSON.parse(localStorage.getItem("feed:" + state.source) || "null");
    if (saved && saved.items.length && Date.now() - saved.at < 6 * 3600e3) {
      state.feedQuery = saved.query; state.feedPage = saved.page; state.feedEnd = false; state.feedItems = [];
      $$("#chips .chip").forEach((c) => c.classList.toggle("active", c.dataset.q === saved.query));
      $("#feedGrid").innerHTML = ""; appendFeed(saved.items);
      return;
    }
  } catch (e) { /* ignore */ }
  loadFeed(chips[personal.length] ? chips[personal.length].query : chips[0].query);
}
function saveFeed() {
  try { localStorage.setItem("feed:" + state.source, JSON.stringify({ query: state.feedQuery, page: state.feedPage, items: state.feedItems.slice(0, 240), at: Date.now() })); } catch (e) { /* full */ }
}

const skelCards = (n) => Array.from({ length: n }, () => `<div class="vcard"><div class="thumb skel"></div><div class="vrow"><div class="skel" style="width:34px;height:34px;border-radius:50%"></div>
  <div style="flex:1"><div class="skel" style="height:14px;width:90%"></div><div class="skel" style="height:12px;margin-top:8px;width:55%"></div></div></div></div>`).join("");

async function loadFeed(query, fromSearch) {
  state.feedQuery = query; state.feedPage = 0; state.feedEnd = false; state.feedItems = [];
  const seq = ++state.feedSeq;
  $$("#chips .chip").forEach((c) => c.classList.toggle("active", !fromSearch && c.dataset.q === query));
  $("#feedGrid").innerHTML = skelCards(12);
  $("#feedMore").innerHTML = "";
  $("#page-feed").scrollTop = 0;
  state.feedLoading = true;
  let r;
  try { r = await api().feed(query, state.source, 0); } catch (e) { r = { ok: false, error: String(e) }; }
  state.feedLoading = false;
  if (seq !== state.feedSeq) return;
  if (!r.ok || !r.items.length) {
    $("#feedGrid").innerHTML = `<div class="placeholder"><div class="big-ico">${icon(r.ok ? "search" : "circle-alert")}</div>
      <h4>${r.ok ? "No results" : "Couldn't load the feed"}</h4><p>${esc(r.ok ? "Try a different search." : r.error)}</p></div>`;
    return;
  }
  $("#feedGrid").innerHTML = "";
  appendFeed(r.items);
}

async function loadMore() {
  state.feedLoading = true;
  const seq = state.feedSeq;
  $("#feedMore").innerHTML = icon("loader-circle", "spin");
  let r;
  try { r = await api().feed(state.feedQuery, state.source, state.feedPage + 1); } catch (e) { r = { ok: false }; }
  state.feedLoading = false;
  if (seq !== state.feedSeq) return;
  if (!r.ok || !r.items.length) { state.feedEnd = true; $("#feedMore").textContent = "You're all caught up"; return; }
  state.feedPage++;
  $("#feedMore").innerHTML = "";
  appendFeed(r.items);
}

function appendFeed(items) {
  const known = new Set(state.feedItems.map((i) => i.url));
  items = items.filter((i) => !known.has(i.url));
  const start = state.feedItems.length;
  state.feedItems.push(...items);
  saveFeed();
  $("#feedGrid").insertAdjacentHTML("beforeend", items.map((it, k) => feedCard(it, start + k)).join(""));
  $$("#feedGrid .vcard:not([data-b])").forEach((c) => {
    c.dataset.b = 1;
    c.addEventListener("click", (e) => {
      const it = state.feedItems[+c.dataset.i];
      const act = e.target.closest("[data-act]");
      if (act) { e.stopPropagation(); quickDownload(it, act.dataset.act); return; }
      if (state.source === "soundcloud") { $("#urlInput").value = it.url; analyze(it.url); return; }
      openWatch(it);
    });
  });
}
function feedCard(it, i) {
  return `<div class="vcard" data-i="${i}" style="animation-delay:${(i % 24) * 18}ms">
    <div class="thumb">${it.thumb ? `<img src="${esc(it.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.opacity=0">` : ""}
      ${it.live ? `<span class="pill-dark live">LIVE</span>` : it.duration ? `<span class="pill-dark dur">${fmtDur(it.duration)}</span>` : ""}
      <div class="hover-actions"><button class="p" data-act="video">${icon("download")}Video</button><button data-act="audio">${icon("music")}Audio</button></div></div>
    <div class="vrow">${avatar(it.uploader)}<div style="min-width:0"><div class="vt">${esc(it.title)}</div><div class="vs">${esc([it.uploader, fmtViews(it.views)].filter(Boolean).join(" · "))}</div></div></div></div>`;
}

/* ---------- watch page ---------- */
async function openWatch(it) {
  go("feed");
  if (state.player) { state.player.destroy(); state.player = null; }
  state.watchUrl = it.url;
  $("#feedView").hidden = true;
  const w = $("#watchView");
  w.hidden = false;
  $("#page-feed").scrollTop = 0;
  w.innerHTML = `<button class="watch-back" id="watchBack">${icon("chevron-left")}Back to feed</button>
    <div class="watch"><div><div class="player skel" id="wPlayer"></div>
      <div class="w-title">${esc(it.title || "Loading…")}</div><div class="w-bar"><div class="w-chan">${avatar(it.uploader)}<div><b>${esc(it.uploader || "")}</b><small></small></div></div></div></div>
      <div class="side-list">${Array.from({ length: 6 }, () => `<div class="side-item"><div class="st skel"></div><div class="sm" style="flex:1"><div class="skel" style="height:12px"></div><div class="skel" style="height:10px;width:60%;margin-top:8px"></div></div></div>`).join("")}</div></div>`;
  $("#watchBack").addEventListener("click", closeWatch);
  const r = await api().watch(it.url);
  if (state.watchUrl !== it.url) return;
  if (!r.ok) {
    $("#wPlayer").className = "player";
    $("#wPlayer").innerHTML = `<div class="err">${esc(friendlyError(r.error))}</div>`;
    return;
  }
  const s = r.sources;
  w.innerHTML = `<button class="watch-back" id="watchBack">${icon("chevron-left")}Back to feed</button>
    <div class="watch">
      <div>
        <div id="wPlayer"></div>
        <div class="w-title">${esc(r.title)}</div>
        <div class="w-bar">
          <div class="w-chan">${avatar(r.uploader)}<div><b>${esc(r.uploader)}</b><small>${r.followers ? fmtNum(r.followers) + " subscribers" : ""}</small></div></div>
          <span class="ad-free">${icon("shield-check")}Ad-free · no tracking</span>
          <button class="btn primary" id="wDlV">${icon("download")}<span>Download video</span></button>
          <button class="btn ghost" id="wDlA">${icon("music")}<span>Audio</span></button>
          <button class="btn ghost" id="wMore" title="All qualities and formats">${icon("settings-2")}<span>More options</span></button>
        </div>
        ${r.chapters.length ? `<div class="chapters">${r.chapters.map((c) => `<button class="chapter" data-t="${c.t}"><b>${fmtDur(c.t)}</b>${esc(c.title)}</button>`).join("")}</div>` : ""}
        <div class="w-desc" id="wDesc"><b>${[fmtViews(r.views), r.likes ? fmtNum(r.likes) + " likes" : "", fmtDate(r.date)].filter(Boolean).join(" · ")}</b>${esc(r.description || "No description.")}
          ${(r.description || "").length > 280 ? `<a class="link more" id="wDescMore">Show more</a>` : ""}</div>
      </div>
      <div class="side-list" id="wSide"><h4>More from ${esc(r.uploader || "this channel")}</h4></div>
    </div>`;
  $("#watchBack").addEventListener("click", closeWatch);
  if (s.qualities.length) {
    state.player = new SyncPlayer($("#wPlayer"), { qualities: s.qualities, poster: r.thumb, preferred: state.settings.player_quality || 1080 });
    state.player.play();
  } else {
    $("#wPlayer").className = "player";
    $("#wPlayer").innerHTML = `<img class="poster" src="${esc(r.thumb)}" alt=""><div class="err">This video can't be played in the app. You can still download it.</div>`;
  }
  const item = { url: r.url, title: r.title, thumb: r.thumb, uploader: r.uploader };
  $("#wDlV").addEventListener("click", () => quickDownload(item, "video"));
  $("#wDlA").addEventListener("click", () => quickDownload(item, "audio"));
  $("#wMore").addEventListener("click", () => { if (state.player) state.player.pause(); $("#urlInput").value = r.url; analyze(r.url); });
  const more = $("#wDescMore");
  if (more) more.addEventListener("click", () => { $("#wDesc").classList.toggle("open"); more.textContent = $("#wDesc").classList.contains("open") ? "Show less" : "Show more"; });
  $$(".chapter").forEach((c) => c.addEventListener("click", () => state.player && (state.player.seek(+c.dataset.t), state.player.play())));
  const ch = r.channel_url ? await api().channel(r.channel_url) : { items: [] };
  if (state.watchUrl !== it.url) return;
  const side = (ch.items || []).filter((x) => x.url !== r.url).slice(0, 12);
  if (!side.length) side.push(...state.feedItems.filter((x) => x.url !== r.url).slice(0, 12));
  $("#wSide").insertAdjacentHTML("beforeend", side.map((x, i) => `<div class="side-item" data-i="${i}"><div class="st">${x.thumb ? `<img src="${esc(x.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}
    ${x.duration ? `<span class="pill-dark">${fmtDur(x.duration)}</span>` : ""}</div><div class="sm"><div class="t">${esc(x.title)}</div><div class="s">${esc([x.uploader, fmtViews(x.views)].filter(Boolean).join(" · "))}</div></div></div>`).join(""));
  $$("#wSide .side-item").forEach((el) => el.addEventListener("click", () => openWatch(side[+el.dataset.i])));
}
function closeWatch() {
  if (state.player) { state.player.destroy(); state.player = null; }
  state.watchUrl = null;
  $("#watchView").hidden = true; $("#watchView").innerHTML = "";
  $("#feedView").hidden = false;
}

/* ================================================================== BROWSER */
function setupBrowser() {
  $("#sites").innerHTML = SITES.map((s) => `<button class="site" data-url="${s.url}"><span class="logo">${siteLogo(s)}</span><span>${s.name}</span></button>`).join("");
  $("#sitesCount").textContent = "+ every other site on the web";
  $$("#sites .site").forEach((b) => b.addEventListener("click", () => openBrowser(b.dataset.url)));
  $("#browseForm").addEventListener("submit", (e) => { e.preventDefault(); openBrowser($("#browseInput").value.trim()); });
}
function renderPrivacyPills() {
  const s = state.settings;
  const pills = [["browser_trackers", "Trackers blocked", "shield-check"], ["browser_fingerprint", "Fingerprint hidden", "fingerprint"],
    ["browser_https_only", "HTTPS only", "lock"], ["browser_clear_on_close", "Forgets on close", "eye-off"], ["browser_gpc", "Do-not-sell signal", "hand"],
    ["proxy", s.proxy ? "Proxy on" : "No proxy", "network"], ["block_adult", "Adult sites blocked", "ban"]];
  $("#privacyPills").innerHTML = pills.map(([k, l, i]) => `<span class="ppill ${s[k] ? "" : "off"}">${icon(s[k] ? i : "circle-alert")}${l}</span>`).join("");
}
async function openBrowser(url) {
  await api().open_browser(url || null);
}

window.app = {
  receiveLink(url) { $("#urlInput").value = url; toast("Link received from the browser", "info"); analyze(url); },
  toast,
  savePlayerQuality(h) { save({ player_quality: h }); },
};

/* ================================================================== DOWNLOADS */
const ACTIVE = ["queued", "downloading", "processing"];
let pollTimer = null;
async function pollJobs() {
  clearTimeout(pollTimer);
  try { const r = await api().jobs(); state.jobs = r.jobs; state.history = r.history; } catch (e) { /* ignore */ }
  const n = activeCount();
  $("#navBadge").hidden = !n;
  $("#navBadge").textContent = n;
  if (state.page === "downloads") renderDownloads();
  renderRecent();
  pollTimer = setTimeout(pollJobs, n ? 600 : 2500);
}
const allItems = () => [...state.jobs, ...state.history];

function setDlView(v) {
  state.dlView = v; localStorage.setItem("dlView", v);
  $$("#dlView button").forEach((b) => b.classList.toggle("active", b.dataset.v === v));
  $("#dlList").classList.toggle("grid-view", v === "grid");
}

function renderDownloads() {
  const list = $("#dlList"), f = state.dlFilter;
  const items = allItems().filter((j) => f === "all" || (f === "active" && ACTIVE.includes(j.status)) || (f === "done" && j.status === "done") || (f === "failed" && ["error", "cancelled"].includes(j.status)));
  if (!items.length) {
    list.innerHTML = `<div class="placeholder"><div class="big-ico">${icon("arrow-down-to-line")}</div><h4>${f === "all" ? "No downloads yet" : "Nothing here"}</h4>
      <p>${f === "all" ? "Paste a link on the Download page, or grab something from the Feed." : "Downloads in this category show up here."}</p></div>`;
    list._els = null;
    return;
  }
  if (!list._els) { list.innerHTML = ""; list._els = new Map(); }
  const keep = new Set();
  items.forEach((j) => {
    keep.add(j.id);
    let el = list._els.get(j.id);
    if (!el) {
      el = document.createElement("div");
      el.innerHTML = `<div class="th">${j.thumb ? `<img src="${esc(j.thumb)}" alt="" referrerpolicy="no-referrer" onerror="this.style.opacity=0">` : ""}<span class="k">${icon(j.kind === "audio" ? "music" : "film")}</span></div>
        <div class="body"><div class="t"></div><div class="s"></div><div class="bar"><i></i></div><div class="err"></div></div><div class="acts"></div>`;
      el.addEventListener("click", (e) => onDlAction(e, el));
      list._els.set(j.id, el);
    }
    el._job = j;
    updateDlRow(el, j);
    list.appendChild(el);
  });
  for (const [id, el] of list._els) if (!keep.has(id)) { el.remove(); list._els.delete(id); }
}

function updateDlRow(el, j) {
  const active = ACTIVE.includes(j.status);
  el.className = "dl " + j.status;
  $(".t", el).textContent = j.title;
  const pct = Math.round(j.progress || 0);
  const eng = j.engine && j.engine !== "yt-dlp" ? `<span class="eng">${esc(j.engine)}</span>` : "";
  let s;
  if (j.status === "queued") s = `<span class="st active">Waiting…</span><span>${esc(j.label)}</span>${eng}`;
  else if (j.status === "downloading") s = `<span class="st active">${j.engine === "streamlink" ? "● REC" : pct + "%"}</span>${j.stage ? `<span>${esc(j.stage)}</span>` : ""}${j.speed ? `<span>${esc(j.speed)}</span>` : ""}${j.eta ? `<span>${esc(j.eta)}${/recorded/.test(j.eta) ? "" : " left"}</span>` : ""}${j.size ? `<span>${esc(j.size)}</span>` : ""}${eng}`;
  else if (j.status === "processing") s = `<span class="st active">${esc(j.stage || "Finishing")}…</span>${eng}`;
  else if (j.status === "done") s = `<span class="st done">Completed</span>${j.size ? `<span>${esc(j.size)}</span>` : ""}<span>${esc(j.label)}</span>${eng}`;
  else if (j.status === "error") s = `<span class="st error">Failed</span><span>${esc(j.label)}</span>${eng}`;
  else s = `<span class="st">Stopped</span><span>${esc(j.label)}</span>`;
  const sEl = $(".s", el);
  if (sEl._html !== s) { sEl.innerHTML = s; sEl._html = s; }
  const bar = $(".bar", el);
  bar.hidden = !active;
  bar.classList.toggle("indet", j.status === "processing" || j.status === "queued" || j.engine === "streamlink" || j.engine === "gallery-dl");
  $("i", bar).style.width = pct + "%";
  const err = $(".err", el);
  err.hidden = j.status !== "error";
  err.textContent = j.error || "";
  err.title = j.error || "";
  const key = active ? "a" : j.status, acts = $(".acts", el);
  if (acts._k !== key) {
    acts._k = key;
    acts.innerHTML = active ? `<button class="icon-btn danger" data-a="cancel" title="${j.engine === "streamlink" ? "Stop recording" : "Stop"}">${icon("x")}</button>`
      : j.status === "done" ? `<button class="icon-btn" data-a="open" title="Play">${icon("play")}</button><button class="icon-btn" data-a="folder" title="Show in folder">${icon("folder-open")}</button><button class="icon-btn danger" data-a="remove" title="Remove from list">${icon("trash-2")}</button>`
      : `<button class="icon-btn" data-a="retry" title="Try again">${icon("rotate-cw")}</button><button class="icon-btn danger" data-a="remove" title="Remove">${icon("trash-2")}</button>`;
  }
}

async function onDlAction(e, el) {
  const b = e.target.closest("[data-a]"), j = el._job;
  if (!b) { if (j.status === "done") api().open_file(j.filepath); return; }
  const a = b.dataset.a;
  if (a === "cancel") await api().cancel(j.id);
  else if (a === "open") { if (!await api().open_file(j.filepath)) toast("The file was moved or deleted", "err"); }
  else if (a === "folder") api().show_in_folder(j.filepath);
  else if (a === "retry") await api().retry(j.id);
  else if (a === "remove") await api().remove(j.id);
  pollJobs();
}
async function clearFinished() {
  if (await confirmSheet("Clear finished downloads?", "This only clears the list. Your files stay where they are.", "Clear")) { await api().clear_finished(); pollJobs(); }
}
function setupDownloads() {
  $$("#dlFilter button").forEach((b) => b.addEventListener("click", () => {
    state.dlFilter = b.dataset.v;
    $$("#dlFilter button").forEach((x) => x.classList.toggle("active", x === b));
    $("#dlList")._els = null; renderDownloads();
  }));
  $$("#dlView button").forEach((b) => b.addEventListener("click", () => setDlView(b.dataset.v)));
  setDlView(state.dlView);
  $("#openFolderBtn").addEventListener("click", () => api().open_folder());
  $("#clearBtn").addEventListener("click", clearFinished);
}

function renderRecent(force) {
  const done = allItems().filter((j) => j.status === "done").slice(0, 4);
  const wrap = $("#recentWrap");
  wrap.hidden = !done.length || (!!state.cur && !force) || ($("#result").innerHTML.includes("media") && !force);
  const key = done.map((d) => d.id).join();
  if (wrap._k === key) return;
  wrap._k = key;
  $("#recentRow").innerHTML = done.map((j, i) => `<div class="vcard" data-i="${i}"><div class="thumb">${j.thumb ? `<img src="${esc(j.thumb)}" alt="" referrerpolicy="no-referrer" onerror="this.style.opacity=0">` : ""}
      <div class="hover-actions"><button class="p" data-act="open">${icon("play")}Play</button><button data-act="folder">${icon("folder-open")}Show</button></div></div>
      <div class="vt" style="margin-top:10px">${esc(j.title)}</div><div class="vs">${esc([j.size, j.label].filter(Boolean).join(" · "))}</div></div>`).join("");
  $$("#recentRow .vcard").forEach((c) => c.addEventListener("click", (e) => {
    const j = done[+c.dataset.i], act = e.target.closest("[data-act]");
    if (act && act.dataset.act === "folder") api().show_in_folder(j.filepath);
    else api().open_file(j.filepath).then((ok) => ok || toast("The file was moved or deleted", "err"));
  }));
}

/* ================================================================== SETTINGS */
const SWITCHES = { setThumb: "embed_thumbnail", setSubs: "embed_subs", setChapters: "embed_chapters", setClip: "clipboard_watch", setLyrics: "save_lyrics", setAria: "use_aria2",
  setAdult: "block_adult", setTrackers: "browser_trackers", setFp: "browser_fingerprint", setHttps: "browser_https_only", setPrivate: "browser_clear_on_close", setGpc: "browser_gpc" };
const SELECTS = { setQuality: "max_height", setAudio: "audio_format", setCookies: "cookies", setSearch: "browser_search" };

function applySettings(s) {
  state.settings = s;
  applyTheme(s.theme || "system");
  $("#folderPath").textContent = s.folder.replace(/^.*[\\/](?=[^\\/]+[\\/][^\\/]+$)/, "…\\");
  $("#folderCard").title = s.folder;
  $("#setFolder").textContent = s.folder;
  for (const [id, k] of Object.entries(SELECTS)) $("#" + id).value = String(s[k]);
  for (const [id, k] of Object.entries(SWITCHES)) $("#" + id).checked = !!s[k];
  $$("#setContainer button").forEach((b) => b.classList.toggle("active", b.dataset.v === s.container));
  $("#setConcurrent").textContent = s.concurrent;
  $("#setConnections").textContent = s.connections;
  if (document.activeElement !== $("#setProxy")) $("#setProxy").value = s.proxy || "";
  renderPrivacyPills();
}
async function save(values) { applySettings(await api().set_settings(values)); }

async function renderEngines() {
  const g = $("#enginesGroup");
  if (!g._done) g.innerHTML = `<div class="row"><div class="row-main muted">Checking engines…</div></div>`;
  const info = await api().engines_info();
  g._done = true;
  g.innerHTML = Object.entries(info.versions).map(([k, v]) => {
    const [desc, ico] = ENGINE_INFO[k] || ["", "cpu"];
    return `<div class="row eng-row"><div class="row-ico">${icon(ico)}</div><div class="row-main"><div class="row-title">${esc(k)}</div><div class="row-sub">${esc(desc)}</div></div>
      <span class="eng-ver ${v ? "" : "missing"}">${esc(v || "missing")}</span><span class="status-dot ${v ? "" : "off"}"></span></div>`;
  }).join("") + `<div class="row eng-row"><div class="row-ico">${icon("shield")}</div><div class="row-main"><div class="row-title">Blocklists</div><div class="row-sub">Trackers and ads · adult sites</div></div>
      <span class="eng-ver">${info.trackers.toLocaleString()} · ${info.adult.toLocaleString()}</span><span class="status-dot"></span></div>`;
  $("#trackSub").textContent = `Strict tracking prevention plus ${info.trackers.toLocaleString()} blocked tracker and ad domains`;
  $("#adultSub").textContent = `Blocks ${info.adult.toLocaleString()} adult websites in downloads, the feed and the browser.`;
  $("#enginesLine").innerHTML = ["yt-dlp", "gallery-dl", "Streamlink", "lux", "you-get", "FFmpeg", "aria2"].filter((k) => info.versions[k]).map((k) => `<span>${k}</span>`).join("");
}

function setupSettings() {
  $("#setFolderBtn").addEventListener("click", pickFolder);
  $("#folderCard").addEventListener("click", () => api().open_folder());
  $$("#setTheme button").forEach((b) => b.addEventListener("click", () => setTheme(b.dataset.v)));
  for (const [id, k] of Object.entries(SELECTS)) $("#" + id).addEventListener("change", (e) => save({ [k]: k === "max_height" ? +e.target.value : e.target.value }));
  for (const [id, k] of Object.entries(SWITCHES)) $("#" + id).addEventListener("change", (e) => save({ [k]: e.target.checked }));
  $$("#setContainer button").forEach((b) => b.addEventListener("click", () => save({ container: b.dataset.v })));
  $$(".stepper").forEach((st) => st.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    const k = st.dataset.key, v = state.settings[k] + +b.dataset.d;
    save({ [k]: Math.min(+st.dataset.max, Math.max(+st.dataset.min, v)) });
  })));
  const px = $("#setProxy");
  px.addEventListener("change", () => {
    const v = px.value.trim();
    if (v && !/^(https?|socks4a?|socks5h?):\/\/[^\s]+:\d+$/i.test(v)) { toast("Use the format socks5://host:port or http://host:port", "err"); return; }
    save({ proxy: v }); toast(v ? "Proxy saved. New downloads and browser windows use it." : "Proxy turned off");
  });
  $("#updateBtn").addEventListener("click", async () => {
    const b = $("#updateBtn");
    b.disabled = true; b.innerHTML = `${icon("loader-circle", "spin")}Updating`;
    const r = await api().update_engine();
    b.disabled = false; b.innerHTML = `${icon("refresh-cw")}Update engines`;
    toast(r.msg, r.ok ? "ok" : "err", 5000);
  });
  $("#sitesBtn").addEventListener("click", showSites);
}

/* ================================================================== BOOT */
function boot() {
  hydrate();
  applyTheme(localStorage.getItem("theme") || "system");
  setSidebar(document.documentElement.classList.contains("sb-collapsed"));
  document.body.style.zoom = zoomLevel;
  $$(".nav-item").forEach((n) => n.addEventListener("click", () => go(n.dataset.page)));
  setupChrome(); setupSidebarTips(); setupHome(); setupFeed(); setupBrowser(); setupDownloads(); setupSettings();
}
document.addEventListener("DOMContentLoaded", boot);
window.addEventListener("pywebviewready", async () => {
  applySettings(await api().get_settings());
  pollJobs();
  checkClipboard();
  renderEngines();
  updateMaxIcon(await api().win_is_max());
  setInterval(() => { if (document.hasFocus()) checkClipboard(); }, 1500);
  $("#urlInput").focus();
});
