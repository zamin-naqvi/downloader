/* Private Browser inside the main window.
   The page itself is a native WebView2 placed exactly over #bwView; this file draws the tabs,
   toolbar, bookmarks and menus, and keeps the native page in the right place. */
"use strict";

const BW = { S: { tabs: [], media: [], bookmarks: [], shield: {} }, covered: false, snap: null, fs: false };
const bwSend = (t, extra = {}) => api().bw({ t, ...extra });
const favImg = (u) => u ? `<img src="${esc(u)}" alt="" onerror="this.outerHTML=icon('globe')">` : icon("globe");
const browsing = () => BW.S.tabs && BW.S.tabs.length > 0;

window.bw = {
  state(S) { BW.S = S; bwRender(); },
  snap(src) {
    const img = $("#bwSnap");
    if (!src) { img.hidden = true; img.removeAttribute("src"); return; }
    img.src = src; img.hidden = false;
  },
  fullscreen(on) { BW.fs = on; document.body.classList.toggle("bw-fs", on); },
};

/* ---------------- placement of the native page ---------------- */
let placeRaf = 0;
function bwPlace() {
  cancelAnimationFrame(placeRaf);
  placeRaf = requestAnimationFrame(() => {
    if (!window.pywebview) return;
    const v = $("#bwView"), r = v.getBoundingClientRect(), d = devicePixelRatio;
    const show = state.page === "browser" && browsing() && r.width > 10 && r.height > 10;
    api().bw_place(Math.round(r.left * d), Math.round(r.top * d), Math.round(r.width * d), Math.round(r.height * d), show);
  });
}
/* HTML can't paint over a native window: while a menu / dialog / toast is open the page is swapped
   for a screenshot of itself. */
function bwCoverCheck() {
  const vis = (s) => { const e = $(s); return e && !e.hidden; };
  const on = state.page === "browser" && browsing() && (vis("#menuPop") || vis("#modal") || vis("#npFull") || vis("#viewer") ||
    vis("#updateBar") || vis("#bwPop") || $("#toasts").children.length > 0 || vis("#npPanel"));
  if (on !== BW.covered) { BW.covered = on; api().bw_cover(on); }
}

/* ---------------- rendering ---------------- */
function bwRender() {
  const S = BW.S, on = browsing();
  $("#page-browser").classList.toggle("browsing", on);
  $("#bwStart").hidden = on;
  $("#bwShell").hidden = !on;
  if (!on) { bwPlace(); return; }
  const narrow = S.tabs.length > 8;
  $("#bwTabs").innerHTML = S.tabs.map((t) => `<div class="bw-tab ${t.id === S.active ? "active" : ""} ${narrow ? "narrow" : ""}" data-id="${t.id}" draggable="true" title="${esc(t.title)}">
      <span class="bw-fav">${t.loading ? icon("loader-circle", "spin") : favImg(t.favicon)}</span>
      <span class="bw-ttl">${esc(t.title || "New tab")}</span><button class="bw-x" data-close="${t.id}" title="Close tab (Ctrl+W)">${icon("x")}</button></div>`).join("")
    + `<button class="bw-new" id="bwNew" title="New tab (Ctrl+T)">${icon("plus")}</button>`;
  if (document.activeElement !== $("#bwAddr")) $("#bwAddr").value = S.url || "";
  $("#bwBack").disabled = !S.canBack;
  $("#bwFwd").disabled = !S.canFwd;
  $("#bwReload").innerHTML = icon(S.loading ? "x" : "rotate-cw");
  const site = $("#bwSite");
  site.classList.toggle("insecure", !S.secure);
  site.innerHTML = icon(S.url ? (S.secure ? "lock" : "lock-open") : "search");
  $("#bwStar").hidden = !S.url;
  $("#bwStar").classList.toggle("on", !!S.bookmarked);
  const sh = S.shield || {};
  const shBtn = $("#bwShield");
  shBtn.classList.toggle("off", !sh.trackers && !sh.tor);
  shBtn.classList.toggle("tor", !!sh.tor);
  shBtn.innerHTML = icon(sh.tor ? "globe-lock" : "shield-check") + `<span>${sh.tor ? "Tor" : S.blocked}</span>`;
  const n = (S.media || []).length;
  $("#bwGrab").hidden = !S.url;
  $("#bwGrab").innerHTML = `${icon("download")}<span>Download</span>${n ? `<b>${n}</b>` : ""}`;
  $("#bwProg").classList.toggle("on", !!S.loading);
  const bar = $("#bwMarks");
  bar.hidden = !S.bar;
  bar.innerHTML = (S.bookmarks || []).length ? S.bookmarks.map((b, i) => `<button class="bw-mark" data-i="${i}" title="${esc(b.url)}">${favImg(b.favicon)}<span>${esc(b.title)}</span></button>`).join("")
    : `<span class="bw-hint">${icon("star")} Bookmark pages with the star in the address bar</span>`;
  if (!$("#bwPop").hidden && $("#bwPop")._kind === "shield") bwShieldPop(true);
  bwPlace();
}

/* ---------------- popovers ---------------- */
function bwPopAt(html, anchor, kind, alignRight = true) {
  const pop = $("#bwPop");
  pop.innerHTML = html;
  pop._kind = kind;
  pop.hidden = false;
  const a = anchor.getBoundingClientRect(), w = pop.offsetWidth;
  pop.style.top = a.bottom + 6 + "px";
  pop.style.left = Math.max(8, Math.min(alignRight ? a.right - w : a.left, innerWidth - w - 8)) + "px";
  bwCoverCheck();
  return pop;
}
function bwPopMenu(items, anchor, kind, alignRight) {
  const pop = bwPopAt(items.map((it, i) => it === "-" ? `<div class="msep"></div>` : it.head ? `<div class="bw-head">${esc(it.head)}</div>`
    : it.html ? `<div class="bw-prow">${it.html}</div>`
    : `<button class="mi" data-i="${i}">${icon(it.icon)}<span class="lbl">${esc(it.label)}</span><span class="kbd">${esc(it.kbd || "")}</span></button>`).join(""), anchor, kind, alignRight);
  pop.onclick = (e) => { const b = e.target.closest(".mi"); if (b) { bwClosePop(); items[+b.dataset.i].run(); } };
  bwBindToggles(pop);
  return pop;
}
function bwClosePop() { $("#bwPop").hidden = true; bwCoverCheck(); }
const bwToggle = (key, label, sub, ico, on) => `<div class="bw-prow">${icon(ico)}<div class="l">${label}<small>${sub}</small></div>
  <label class="switch"><input type="checkbox" data-k="${key}" ${on ? "checked" : ""}><i></i></label></div>`;
function bwBindToggles(pop) {
  $$("input[data-k]", pop).forEach((i) => i.onchange = async () => {
    if (i.dataset.k === "tor") { await api().tor_set(i.checked); bwClosePop(); toast(i.checked ? "Connecting to Tor… tabs reopen once it's ready" : "Tor is off", "info", 3500); if (window.torRefresh) torRefresh(); return; }
    bwSend("setopt", { k: i.dataset.k, v: i.checked });
  });
  $$("select[data-k]", pop).forEach((s) => s.onchange = () => bwSend("setopt", { k: s.dataset.k, v: s.value }));
}
function bwShieldPop(refresh) {
  const pop = $("#bwPop");
  if (!refresh && !pop.hidden && pop._kind === "shield") { bwClosePop(); return; }
  const S = BW.S, sh = S.shield || {};
  const host = (S.url.match(/^https?:\/\/([^/]+)/) || [])[1] || "this page";
  bwPopAt(`<div class="bw-head">Protection on ${esc(host)}</div>
    <div class="bw-count"><div><b>${S.blocked}</b><span>trackers, ads and pop-ups blocked</span></div><div><b>${sh.tor ? "Hidden" : "Visible"}</b><span>your IP address</span></div></div>
    ${bwToggle("browser_trackers", "Block trackers and ads", "65k-domain blocklist + strict mode", "shield-check", sh.trackers)}
    ${bwToggle("browser_fingerprint", "Fingerprint protection", "Canvas, WebGL and audio noise", "fingerprint", sh.fingerprint)}
    ${bwToggle("browser_https_only", "HTTPS only", "Upgrade every connection", "lock", sh.https)}
    ${bwToggle("browser_gpc", "Do-not-sell signal", "Global Privacy Control + DNT", "hand", sh.gpc)}
    ${bwToggle("tor", "Hide my IP with Tor", S.torState === "connecting" ? "Connecting…" : "Free · slower", "globe-lock", S.torState === "on" || S.torState === "connecting")}`, $("#bwShield"), "shield");
  bwBindToggles(pop);
}

function setupBw() {
  $("#bwTabs").addEventListener("click", (e) => {
    const x = e.target.closest("[data-close]");
    if (x) { e.stopPropagation(); bwSend("close", { id: x.dataset.close }); return; }
    if (e.target.closest("#bwNew")) { bwSend("newtab"); return; }
    const t = e.target.closest(".bw-tab");
    if (t) bwSend("select", { id: t.dataset.id });
  });
  $("#bwTabs").addEventListener("auxclick", (e) => { const t = e.target.closest(".bw-tab"); if (t && e.button === 1) bwSend("close", { id: t.dataset.id }); });
  $("#bwTabs").addEventListener("dblclick", (e) => { if (!e.target.closest(".bw-tab")) bwSend("newtab"); });
  let dragId = null;
  $("#bwTabs").addEventListener("dragstart", (e) => { const t = e.target.closest(".bw-tab"); if (t) { dragId = t.dataset.id; t.classList.add("dragging"); } });
  $("#bwTabs").addEventListener("dragover", (e) => { if (dragId) e.preventDefault(); });
  $("#bwTabs").addEventListener("drop", (e) => {
    e.preventDefault();
    const tabs = $$(".bw-tab"), over = e.target.closest(".bw-tab");
    if (dragId) bwSend("move", { id: dragId, to: over ? tabs.indexOf(over) : tabs.length - 1 });
    dragId = null;
  });
  $("#bwTabs").addEventListener("dragend", () => { dragId = null; });
  $("#bwTabs").addEventListener("contextmenu", (e) => {
    const t = e.target.closest(".bw-tab");
    if (!t) return;
    e.preventDefault();
    bwSend("select", { id: t.dataset.id });
    bwPopMenu([{ label: "New tab", icon: "plus", kbd: "Ctrl+T", run: () => bwSend("newtab") },
      { label: "Duplicate tab", icon: "copy", run: () => bwSend("duplicate") },
      { label: "Open in its own window", icon: "app-window", run: () => api().open_browser_window(BW.S.url) },
      { label: "Close tab", icon: "x", kbd: "Ctrl+W", run: () => bwSend("close", { id: t.dataset.id }) }], t, "tab", false);
  });
  $("#bwMarks").addEventListener("click", (e) => { const b = e.target.closest(".bw-mark"); if (b) bwSend("open", { url: BW.S.bookmarks[+b.dataset.i].url }); });
  $("#bwMarks").addEventListener("auxclick", (e) => { const b = e.target.closest(".bw-mark"); if (b && e.button === 1) bwSend("open", { url: BW.S.bookmarks[+b.dataset.i].url, newtab: true }); });
  $("#bwMarks").addEventListener("contextmenu", (e) => {
    const b = e.target.closest(".bw-mark");
    if (!b) return;
    e.preventDefault();
    const bm = BW.S.bookmarks[+b.dataset.i];
    bwPopMenu([{ label: "Open in new tab", icon: "plus", run: () => bwSend("open", { url: bm.url, newtab: true }) },
      { label: "Remove bookmark", icon: "trash-2", run: () => save({ bookmarks: BW.S.bookmarks.filter((x) => x.url !== bm.url) }).then(() => api().bw_push()) }], b, "mark", false);
  });
  $("#bwBack").onclick = () => bwSend("back");
  $("#bwFwd").onclick = () => bwSend("fwd");
  $("#bwReload").onclick = () => bwSend(BW.S.loading ? "stop" : "reload");
  $("#bwHome").onclick = () => bwSend("home");
  $("#bwStar").onclick = () => bwSend("bookmark");
  $("#bwOmni").onsubmit = (e) => { e.preventDefault(); bwSend("nav", { url: $("#bwAddr").value }); $("#bwAddr").blur(); };
  $("#bwAddr").addEventListener("focus", () => setTimeout(() => $("#bwAddr").select(), 0));
  $("#bwShield").onclick = () => bwShieldPop(false);
  $("#bwSite").onclick = () => {
    const S = BW.S;
    if (!S.url) { $("#bwAddr").focus(); return; }
    bwPopMenu([{ head: S.secure ? "Connection is secure" : "Connection is not secure" },
      { html: `${icon(S.secure ? "lock" : "lock-open")}<div class="l">${S.secure ? "Your data is encrypted with HTTPS." : "Anyone on your network can see this page."}<small>${esc(S.url)}</small></div>` },
      "-", { label: "Copy link", icon: "copy", run: () => { navigator.clipboard.writeText(S.url); toast("Link copied", "ok", 1400); } }], $("#bwSite"), "site", false);
  };
  $("#bwGrab").onclick = () => {
    const media = BW.S.media || [];
    const flash = () => { const b = $("#bwGrab span"); if (b) { b.textContent = "Sent ✓"; setTimeout(() => bwRender(), 1500); } };
    if (!media.length) { bwSend("grab"); flash(); return; }
    bwPopMenu([{ label: "Download this page (best quality)", icon: "sparkles", run: () => { bwSend("grab"); flash(); } }, "-", { head: "Streams found on this page" },
      ...media.slice().reverse().map((m) => ({ label: `${m.kind} · ${m.name}`, icon: m.kind === "HLS" || m.kind === "DASH" ? "radio" : "file-video", run: () => bwSend("grabmedia", { url: m.url, kind: m.kind }) }))], $("#bwGrab"), "grab");
  };
  $("#bwMenu").onclick = () => {
    const pop = $("#bwPop"), S = BW.S, sh = S.shield || {};
    if (!pop.hidden && pop._kind === "settings") { bwClosePop(); return; }
    bwPopMenu([{ label: "New tab", icon: "plus", kbd: "Ctrl+T", run: () => bwSend("newtab") },
      { label: "Duplicate tab", icon: "copy", run: () => bwSend("duplicate") },
      { label: "Open in its own window", icon: "app-window", run: () => api().open_browser_window(S.url) },
      { html: `${icon("zoom-in")}<div class="l">Zoom</div><div class="bw-zoom"><button data-z="out">−</button><span>${S.zoom || 100}%</span><button data-z="in">+</button></div>` },
      "-", { head: "Settings" },
      { html: `${icon("search")}<div class="l">Search engine</div><select data-k="browser_search">${[["duckduckgo", "DuckDuckGo"], ["brave", "Brave"], ["startpage", "Startpage"], ["google", "Google"]].map(([v, n]) => `<option value="${v}" ${S.search === v ? "selected" : ""}>${n}</option>`).join("")}</select>` },
      { html: `${icon("bookmark")}<div class="l">Bookmarks bar</div><label class="switch"><input type="checkbox" data-k="browser_bookmarks_bar" ${S.bar ? "checked" : ""}><i></i></label>` },
      { html: `${icon("eye-off")}<div class="l">Forget everything on close<small>Next time the browser starts</small></div><label class="switch"><input type="checkbox" data-k="browser_clear_on_close" ${sh.private ? "checked" : ""}><i></i></label>` },
      { html: `${icon("ban")}<div class="l">Block adult sites</div><label class="switch"><input type="checkbox" data-k="block_adult" ${S.adult ? "checked" : ""}><i></i></label>` },
      "-",
      { label: "Sign in to sites for downloads", icon: "log-in", run: () => api().sign_in() },
      { label: "Clear browsing data now", icon: "trash-2", run: () => bwSend("clear") },
      { label: "Developer tools", icon: "code", kbd: "F12", run: () => bwSend("devtools") }], $("#bwMenu"), "settings");
    $$("[data-z]", $("#bwPop")).forEach((b) => b.onclick = (e) => {
      e.stopPropagation(); bwSend("zoom", { v: b.dataset.z });
      setTimeout(() => { const s = $(".bw-zoom span"); if (s) s.textContent = (BW.S.zoom || 100) + "%"; }, 200);
    });
  };
  document.addEventListener("mousedown", (e) => { if (!$("#bwPop").hidden && !e.target.closest("#bwPop, #bwMenu, #bwGrab, #bwShield, #bwSite")) bwClosePop(); });
  document.addEventListener("keydown", (e) => {
    if (state.page !== "browser") return;
    const k = e.key.toLowerCase();
    if (e.key === "Escape" && !$("#bwPop").hidden) { bwClosePop(); return; }
    if (!e.ctrlKey || !browsing()) return;
    if (k === "w") { e.preventDefault(); bwSend("close", { id: BW.S.active }); }
    else if (k === "l") { e.preventDefault(); $("#bwAddr").focus(); }
    else if (k === "d") { e.preventDefault(); bwSend("bookmark"); }
    else if (k === "r") { e.preventDefault(); bwSend("reload"); }
    else if (k === "tab") { e.preventDefault(); bwSend("cycle", { d: e.shiftKey ? -1 : 1 }); }
  }, true);
  // keep the native page glued to its slot
  new ResizeObserver(bwPlace).observe($("#bwView"));
  addEventListener("resize", bwPlace);
  $(".main").addEventListener("transitionend", bwPlace);
  new MutationObserver(bwCoverCheck).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
}

/* ---------------- hooks ---------------- */
const _goBw = go;
go = function (page) { _goBw(page); bwPlace(); bwCoverCheck(); if (page === "browser") api().bw_push(); };
openBrowser = async function (url) { go("browser"); await api().open_browser(url || null); };
document.addEventListener("DOMContentLoaded", setupBw);
window.addEventListener("pywebviewready", () => api().bw_push());
