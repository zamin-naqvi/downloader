/* Music tab (YouTube Music), Spotify links, the global audio player bar and the media Library. */
"use strict";

/* ================================================================== AUDIO ENGINE */
const NP = {
  audio: new Audio(), queue: [], idx: -1, shuffle: false, repeat: "off", panel: null, offset: 0, cur: null,
  lyricsId: null, loadSeq: 0,
};
NP.audio.preload = "auto";

const ytThumb = (id) => id ? `https://i.ytimg.com/vi/${id}/hqdefault.jpg` : "";
const coverOf = (t) => t.thumb || ytThumb(t.id) || "logo.png";
// broken / missing cover -> YouTube's own thumbnail -> app logo
window.coverFallback = (img, id) => {
  if (id && !img.dataset.f) { img.dataset.f = 1; img.src = ytThumb(id); return; }
  img.onerror = null; img.src = "logo.png";
};
const coverImg = (t, cls = "") => `<img class="${cls}" src="${esc(coverOf(t))}" alt="" referrerpolicy="no-referrer" onerror="coverFallback(this, '${esc(t.id || "")}')">`;
function setNowbar(show) { $("#nowbar").hidden = !show; document.body.classList.toggle("has-nowbar", show); if (!show) closePanel(); }

/** Play a list of tracks starting at index. Track: {id (YouTube id) | path | spotify{title,artist}, title, artist, thumb, duration} */
async function playQueue(tracks, start = 0, { radio = false } = {}) {
  NP.queue = tracks.slice();
  NP.idx = start;
  NP.radio = radio;
  await playCurrent();
}
async function playTrack(t, { radio = true } = {}) {
  await playQueue([t], 0, { radio });
  if (radio && t.id) extendRadio(t.id);
}
async function extendRadio(id) {
  const r = await api().music_next(id);
  if (!r.ok) return;
  const have = new Set(NP.queue.map((x) => x.id));
  NP.queue.push(...r.data.tracks.filter((x) => !have.has(x.id)));
  if (NP.cur && NP.cur.id === id) NP.lyricsId = r.data.lyrics;
  if (NP.panel === "queue") renderPanel();
}

async function resolveSrc(t) {
  if (t.path) {
    const r = await api().play_local(t.path);
    if (!r.ok) throw new Error(r.error);
    t.duration = t.duration || r.duration;
    t.reload = r.seek_reload;
    t.thumb = t.thumb || r.cover;
    t.title = t.title || r.title;
    t.artist = t.artist || r.artist;
    return r.src;
  }
  if (!t.id && t.spotify) {
    const m = await api().music_match(t.title, t.artist, t.duration);
    if (!m.ok || !m.data) throw new Error("No match on YouTube Music");
    t.id = m.data.id;
    t.thumb = t.thumb || m.data.thumb;
  }
  const r = await api().music_stream(t.id);
  if (!r.ok) throw new Error(r.error);
  t.duration = t.duration || r.duration;
  return r.src;
}

async function playCurrent() {
  const t = NP.queue[NP.idx];
  if (!t) return;
  const seq = ++NP.loadSeq;
  NP.cur = t; NP.offset = 0; NP.lyricsId = null;
  setNowbar(true);
  $("#nbTitle").textContent = t.title || "Loading…";
  $("#nbArtist").textContent = t.artist || "";
  $("#nbCover").dataset.f = ""; $("#nbCover").src = coverOf(t);
  $("#nbPlay").classList.add("load");
  $("#nbPlay").innerHTML = icon("loader-circle", "spin");
  $("#nbDl").hidden = !!t.path;
  if (state.player) state.player.pause();
  if (state.homePlayer) state.homePlayer.pause();
  markPlaying();
  try {
    const src = await resolveSrc(t);
    if (seq !== NP.loadSeq) return;
    NP.audio.src = src;
    NP.src = src;
    await NP.audio.play().catch(() => {});
    $("#nbTitle").textContent = t.title;
    $("#nbArtist").textContent = t.artist || "";
    $("#nbCover").dataset.f = ""; $("#nbCover").src = coverOf(t);
    if ("mediaSession" in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: t.artist || "", artwork: t.thumb ? [{ src: t.thumb, sizes: "512x512" }] : [] });
    }
    if (t.id && !NP.lyricsId) api().music_next(t.id).then((r) => { if (r.ok && NP.cur === t) { NP.lyricsId = r.data.lyrics; if (NP.panel === "lyrics") renderPanel(); } });
    if (NP.radio && NP.idx >= NP.queue.length - 2 && t.id) extendRadio(t.id);
    const nx = NP.queue[NP.idx + 1];
    if (nx && nx.id) api().music_prefetch(nx.id);   // next song starts instantly
    NP.fails = 0;
    if (NP.panel) renderPanel();
    if (!$("#npFull").hidden) renderNP();
  } catch (e) {
    if (seq !== NP.loadSeq) return;
    NP.fails = (NP.fails || 0) + 1;
    toast(`Couldn't play “${t.title}”: ${String(e.message || e).slice(0, 90)}`, "err", 3500);
    // skip a broken song, but don't run through the whole queue if everything is failing
    if (NP.fails < 2 && NP.idx < NP.queue.length - 1) { NP.idx++; playCurrent(); } else syncPlayBtn();
  }
}

function syncPlayBtn() {
  const b = $("#nbPlay");
  b.classList.remove("load");
  b.innerHTML = icon(NP.audio.paused ? "play" : "pause");
  $("#npFull").classList.toggle("paused", NP.audio.paused);
}

/* ---------- lyrics (synced from LRCLIB, plain fallback) ---------- */
async function getLyrics(t) {
  if (t._lyrics) return t._lyrics;
  if (!NP.lyricsId && t.id) { const r = await api().music_next(t.id); if (r.ok && NP.cur === t) NP.lyricsId = r.data.lyrics; }
  const r = await api().lyrics_for(t.title || "", t.artist || "", t.duration || null, NP.lyricsId || null);
  t._lyrics = r.ok ? r.data : { synced: [], text: "" };
  return t._lyrics;
}
function renderLyrics(box, ly) {
  if (ly.synced && ly.synced.length) {
    box.innerHTML = `<div class="lyr synced">${ly.synced.map((x, i) => `<p data-i="${i}" data-t="${x.t}">${esc(x.l) || "♪"}</p>`).join("")}</div><div class="lyr-src">Lyrics: ${esc(ly.source)}</div>`;
    $$("p", box).forEach((p) => p.addEventListener("click", () => npSeek(+p.dataset.t)));
    box._synced = ly.synced; box._cur = -1;
    syncLyrics(true);
  } else if (ly.text) {
    box.innerHTML = `<div class="lyr plain">${esc(ly.text)}</div><div class="lyr-src">Lyrics: ${esc(ly.source)}</div>`;
    box._synced = null;
  } else {
    box.innerHTML = `<div class="lyr-none">${icon("mic-vocal")}<p>${ly.instrumental ? "Instrumental" : "No lyrics for this song yet."}</p></div>`;
    box._synced = null;
  }
}
function syncLyrics(force) {
  const t = npTime() + 0.25;
  $$("#npBody, #npPanel .pb").forEach((box) => {
    const s = box._synced;
    if (!s) return;
    let i = s.length - 1;
    while (i >= 0 && s[i].t > t) i--;
    if (i === box._cur && !force) return;
    box._cur = i;
    $$("p", box).forEach((p, k) => { p.classList.toggle("on", k === i); p.classList.toggle("past", k < i); });
    const p = $(`p[data-i="${Math.max(0, i)}"]`, box);
    if (p && !box.matches(":hover")) box.scrollTo({ top: p.offsetTop - box.clientHeight * 0.35, behavior: force ? "auto" : "smooth" });
  });
}

/* ---------- full now-playing view (big cover art) ---------- */
NP.fullTab = "lyrics";
function openNP() { if (!NP.cur) return; $("#npFull").hidden = false; closePanel(); renderNP(); }
function closeNP() { $("#npFull").hidden = true; }
async function renderNP() {
  const t = NP.cur, el = $("#npFull");
  if (!t || el.hidden) return;
  const art = coverOf(t).replace(/=w\d+-h\d+/, "=w1200-h1200").replace("/hqdefault.jpg", "/maxresdefault.jpg");
  el.innerHTML = `<div class="np-bg" style="background-image:url('${esc(art)}')"></div><div class="np-shade"></div>
    <button class="np-close" title="Close (Esc)">${icon("chevron-down")}</button>
    <div class="np-in">
      <div class="np-left"><img class="np-art" src="${esc(art)}" alt="" referrerpolicy="no-referrer" onerror="this.onerror=null;this.src='${esc(coverOf(t))}'">
        <div class="np-title">${esc(t.title)}</div><div class="np-artist">${esc(t.artist || "")}</div></div>
      <div class="np-right"><div class="np-tabs"><button data-t="lyrics" class="${NP.fullTab === "lyrics" ? "on" : ""}">Lyrics</button><button data-t="queue" class="${NP.fullTab === "queue" ? "on" : ""}">Up next</button></div>
        <div class="np-body" id="npBody"><div class="muted">Loading…</div></div></div>
    </div>`;
  el.classList.toggle("paused", NP.audio.paused);
  $(".np-close", el).addEventListener("click", closeNP);
  $$(".np-tabs button", el).forEach((b) => b.addEventListener("click", () => { NP.fullTab = b.dataset.t; renderNP(); }));
  const body = $("#npBody");
  if (NP.fullTab === "queue") {
    body.innerHTML = NP.queue.map((q, i) => `<div class="qrow ${i === NP.idx ? "cur" : ""}" data-i="${i}">${coverImg(q)}<div class="qm"><div class="qt">${esc(q.title)}</div><div class="qa">${esc(q.artist || "")}</div></div>
      <span class="muted" style="font-size:11.5px">${q.duration ? fmtDur(q.duration) : ""}</span></div>`).join("");
    $$(".qrow", body).forEach((r) => r.addEventListener("click", () => { NP.idx = +r.dataset.i; playCurrent(); }));
    const cur = $(".qrow.cur", body); if (cur) cur.scrollIntoView({ block: "center" });
    return;
  }
  const ly = await getLyrics(t);
  if (NP.cur !== t || el.hidden || NP.fullTab !== "lyrics") return;
  renderLyrics(body, ly);
}
const npTime = () => NP.offset + NP.audio.currentTime;
const npDur = () => (NP.cur && NP.cur.duration) || NP.audio.duration || 0;
function npSeek(t) {
  t = Math.max(0, Math.min(t, npDur() - 0.5));
  if (NP.cur && NP.cur.reload) {
    NP.offset = t;
    NP.audio.src = NP.src + (NP.src.includes("?") ? "&" : "?") + "t=" + t.toFixed(2);
    NP.audio.play().catch(() => {});
  } else NP.audio.currentTime = t;
}
function npNext(auto) {
  if (!NP.queue.length) return;
  if (auto && NP.repeat === "one") { npSeek(0); NP.audio.play(); return; }
  if (NP.shuffle && NP.queue.length > 1) {
    let i; do { i = Math.floor(Math.random() * NP.queue.length); } while (i === NP.idx);
    NP.idx = i;
  } else if (NP.idx < NP.queue.length - 1) NP.idx++;
  else if (NP.repeat === "all") NP.idx = 0;
  else { if (auto) { syncPlayBtn(); return; } return; }
  playCurrent();
}
function npPrev() {
  if (npTime() > 4 || NP.idx === 0) { npSeek(0); return; }
  NP.idx--; playCurrent();
}
function npToggle() {
  if (!NP.cur) return;
  if (NP.audio.paused) { if (state.player) state.player.pause(); NP.audio.play().catch(() => {}); } else NP.audio.pause();
}

function setupNowbar() {
  const a = NP.audio;
  a.addEventListener("play", syncPlayBtn);
  a.addEventListener("pause", syncPlayBtn);
  a.addEventListener("playing", syncPlayBtn);
  a.addEventListener("waiting", () => { $("#nbPlay").innerHTML = icon("loader-circle", "spin"); $("#nbPlay").classList.add("load"); });
  a.addEventListener("ended", () => npNext(true));
  a.addEventListener("timeupdate", () => {
    syncLyrics(false);
    const d = npDur(), t = npTime();
    $("#nbCur").textContent = fmtDur(t);
    $("#nbDur").textContent = fmtDur(d);
    $("#nbTrack .fill").style.width = d ? (t / d * 100) + "%" : 0;
    if (a.buffered.length && d) $("#nbTrack .buf").style.width = ((NP.offset + a.buffered.end(a.buffered.length - 1)) / d * 100) + "%";
  });
  a.addEventListener("error", async () => {
    const t = NP.cur;
    if (!a.getAttribute("src") || !t) return;
    // YouTube sometimes rejects a stream link: get a fresh one once and resume where we were
    if (t.id && !t._retried) {
      t._retried = true;
      const at = npTime(), seq = NP.loadSeq;
      const r = await api().music_stream(t.id, true);
      if (r.ok && NP.cur === t && seq === NP.loadSeq) { NP.src = r.src; a.src = r.src; a.currentTime = at; a.play().catch(() => {}); return; }
    }
    toast(`Couldn't play “${t.title}”, skipping`, "err"); npNext(true);
  });
  $("#nbPlay").addEventListener("click", npToggle);
  $("#nbNext").addEventListener("click", () => npNext(false));
  $("#nbPrev").addEventListener("click", npPrev);
  $("#nbShuffle").addEventListener("click", () => { NP.shuffle = !NP.shuffle; $("#nbShuffle").classList.toggle("on", NP.shuffle); });
  $("#nbRepeat").addEventListener("click", () => {
    NP.repeat = { off: "all", all: "one", one: "off" }[NP.repeat];
    $("#nbRepeat").classList.toggle("on", NP.repeat !== "off");
    $("#nbRepeat").innerHTML = icon(NP.repeat === "one" ? "repeat-1" : "repeat");
  });
  const track = $("#nbTrack");
  const pos = (e) => { const b = track.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)); };
  track.addEventListener("mousedown", (e) => {
    e.preventDefault();
    const show = (ev) => { $("#nbTrack .fill").style.width = pos(ev) * 100 + "%"; };
    show(e);
    const up = (ev) => { document.removeEventListener("mousemove", show); document.removeEventListener("mouseup", up); npSeek(pos(ev) * npDur()); };
    document.addEventListener("mousemove", show);
    document.addEventListener("mouseup", up);
  });
  const vol = $("#nbVol");
  vol.value = localStorage.getItem("vol") || 1;
  a.volume = +vol.value;
  vol.addEventListener("input", () => { a.volume = +vol.value; a.muted = false; localStorage.setItem("vol", vol.value); syncMute(); });
  const syncMute = () => { $("#nbMute").innerHTML = icon(a.muted || a.volume === 0 ? "volume-x" : "volume-2"); };
  $("#nbMute").addEventListener("click", () => { a.muted = !a.muted; syncMute(); });
  $("#nbClose").addEventListener("click", () => { a.pause(); a.removeAttribute("src"); a.load(); NP.cur = null; NP.queue = []; setNowbar(false); closeNP(); markPlaying(); });
  $("#nbQueue").addEventListener("click", () => togglePanel("queue"));
  $("#nbLyrics").addEventListener("click", () => togglePanel("lyrics"));
  $("#nbDl").addEventListener("click", () => { const t = NP.cur; if (t && t.id) downloadSong(t); });
  $("#npOpen").addEventListener("click", () => ($("#npFull").hidden ? openNP() : closeNP()));
  $("#nbCover").addEventListener("error", () => { const t = NP.cur; if (t) coverFallback($("#nbCover"), t.id); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#npFull").hidden) closeNP(); });
  if ("mediaSession" in navigator) {
    navigator.mediaSession.setActionHandler("play", npToggle);
    navigator.mediaSession.setActionHandler("pause", npToggle);
    navigator.mediaSession.setActionHandler("nexttrack", () => npNext(false));
    navigator.mediaSession.setActionHandler("previoustrack", npPrev);
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== " " || !NP.cur || ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(document.activeElement.tagName)) return;
    if (state.player && document.querySelector("#watchView:not([hidden])") && state.page === "feed") return;
    if (!$("#viewer").hidden) return;
    e.preventDefault(); npToggle();
  });
}

function togglePanel(kind) {
  if (NP.panel === kind) { closePanel(); return; }
  NP.panel = kind;
  $("#nbQueue").classList.toggle("on", kind === "queue");
  $("#nbLyrics").classList.toggle("on", kind === "lyrics");
  renderPanel();
}
function closePanel() { NP.panel = null; $("#npPanel").hidden = true; $("#nbQueue").classList.remove("on"); $("#nbLyrics").classList.remove("on"); }
async function renderPanel() {
  const p = $("#npPanel");
  p.hidden = false;
  if (NP.panel === "queue") {
    p.innerHTML = `<div class="ph"><h4>Up next</h4><button class="icon-btn" data-x>${icon("x")}</button></div><div class="pb">${NP.queue.map((t, i) => `
      <div class="qrow ${i === NP.idx ? "cur" : ""}" data-i="${i}">${coverImg(t)}<div class="qm"><div class="qt">${esc(t.title)}</div><div class="qa">${esc(t.artist || "")}</div></div>
      <span class="muted" style="font-size:11.5px">${t.duration ? fmtDur(t.duration) : ""}</span></div>`).join("")}</div>`;
    $$(".qrow", p).forEach((r) => r.addEventListener("click", () => { NP.idx = +r.dataset.i; playCurrent(); }));
    const cur = $(".qrow.cur", p); if (cur) cur.scrollIntoView({ block: "center" });
  } else {
    p.innerHTML = `<div class="ph"><h4>Lyrics</h4><button class="icon-btn" data-x>${icon("x")}</button></div><div class="pb"><div class="lyr-none"><p>Loading…</p></div></div>`;
    $("[data-x]", p).addEventListener("click", closePanel);
    const t = NP.cur;
    const ly = await getLyrics(t);
    if (NP.cur !== t || NP.panel !== "lyrics") return;
    renderLyrics($(".pb", p), ly);
    return;
  }
  $("[data-x]", p).addEventListener("click", closePanel);
}
function markPlaying() {
  const id = NP.cur && (NP.cur.id || NP.cur.path);
  $$("[data-tid]").forEach((el) => el.classList.toggle("playing", !!id && el.dataset.tid === id));
}

async function downloadSong(t) {
  const s = state.settings;
  if (!t.id && t.spotify) {
    const m = await api().music_match(t.title, t.artist, t.duration);
    if (!m.ok || !m.data) { toast(`No match for “${t.title}”`, "err"); return; }
    t.id = m.data.id;
  }
  await startDownload({ url: `https://music.youtube.com/watch?v=${t.id}`, title: t.artist ? `${t.artist} - ${t.title}` : t.title, thumb: t.thumb,
    uploader: t.artist, kind: "audio", label: (s.audio_format || "mp3").toUpperCase() });
}

/* ================================================================== MUSIC PAGE */
const MUSIC = { view: "home", stack: [] };
function trackRows(tracks, { numbered = true } = {}) {
  return `<div class="tracks">${tracks.map((t, i) => `<div class="trow" data-i="${i}" data-tid="${esc(t.id || "")}">
    <span class="tn"><span class="num">${numbered ? i + 1 : ""}</span>${icon("play")}</span>
    ${coverImg(t)}
    <div style="min-width:0"><div class="tt">${esc(t.title)}${t.explicit ? `<span class="exp">E</span>` : ""}</div><div class="ta">${esc(t.artist || "")}</div></div>
    <div class="ta alb">${esc(t.album || "")}</div><span class="td">${t.duration ? fmtDur(t.duration) : ""}</span>
    <span class="tacts"><button class="icon-btn" data-a="dl" title="Download">${icon("download")}</button></span></div>`).join("")}</div>`;
}
function bindTracks(root, tracks) {
  $$(".trow", root).forEach((r) => r.addEventListener("click", (e) => {
    const i = +r.dataset.i;
    if (e.target.closest('[data-a="dl"]')) { downloadSong(tracks[i]); return; }
    playQueue(tracks, i, { radio: tracks.length < 3 });
    if (tracks.length < 3 && tracks[i].id) extendRadio(tracks[i].id);
  }));
  markPlaying();
}
function mcard(c, i) {
  const sub = c.type === "track" ? c.artist : c.sub;
  return `<div class="mcard ${c.type === "artist" ? "artist" : ""} ${c.type === "track" && c.video ? "video" : ""}" data-i="${i}" data-tid="${esc(c.type === "track" ? c.id : "")}">
    <div class="cover"><img src="${esc(c.thumb || ytThumb(c.type === "track" ? c.id : ""))}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="coverFallback(this, '${esc(c.type === "track" ? c.id : "")}')">
    ${c.type !== "artist" ? `<button class="pbtn" title="Play">${icon("play")}</button>` : ""}</div>
    <div class="mt">${esc(c.title)}</div><div class="ms">${esc(sub || ({ album: "Album", playlist: "Playlist", artist: "Artist" }[c.type] || ""))}</div></div>`;
}
function bindCards(root, cards) {
  $$(".mcard", root).forEach((el) => el.addEventListener("click", (e) => {
    const c = cards[+el.dataset.i];
    if (c.type === "track") { playTrack(c); return; }
    if (e.target.closest(".pbtn")) { openCollection(c, true); return; }
    openCollection(c);
  }));
  markPlaying();
}
const musicSkel = () => `<div class="shelf"><div class="skel" style="height:22px;width:200px"></div><div class="shelf-row" style="margin-top:12px">${Array.from({ length: 7 }, () => `<div><div class="skel" style="aspect-ratio:1;border-radius:10px"></div><div class="skel" style="height:12px;margin-top:10px;width:80%"></div></div>`).join("")}</div></div>`.repeat(3);
function musicError(msg) { return `<div class="placeholder"><div class="big-ico">${icon("circle-alert")}</div><h4>Couldn't load YouTube Music</h4><p>${esc(msg)}</p></div>`; }

async function musicHome() {
  MUSIC.view = "home";
  const body = $("#musicBody");
  body.innerHTML = musicSkel();
  const r = await api().music_home();
  if (MUSIC.view !== "home") return;
  if (!r.ok) { body.innerHTML = musicError(r.error); return; }
  const all = [];
  body.innerHTML = r.data.map((s) => {
    const start = all.length;
    all.push(...s.items);
    return `<div class="shelf"><h3>${esc(s.title)}</h3><div class="shelf-row">${s.items.map((c, k) => mcard(c, start + k)).join("")}</div></div>`;
  }).join("");
  bindCards(body, all);
}

async function musicSearch(q) {
  q = (q || "").trim();
  if (!q) return musicHome();
  if (/open\.spotify\.com\//.test(q)) { openSpotify(q, $("#musicBody")); return; }
  MUSIC.view = "search:" + q;
  const body = $("#musicBody");
  body.innerHTML = musicSkel();
  const r = await api().music_search(q);
  if (MUSIC.view !== "search:" + q) return;
  if (!r.ok) { body.innerHTML = musicError(r.error); return; }
  const d = r.data, cards = [];
  const shelf = (title, items) => { if (!items.length) return ""; const s = cards.length; cards.push(...items); return `<div class="shelf"><h3>${title}</h3><div class="shelf-row">${items.map((c, k) => mcard(c, s + k)).join("")}</div></div>`; };
  const top = d.top;
  body.innerHTML = `
    <div class="top-result">
      ${top ? `<div><h3 style="font-size:19px;font-weight:720;margin-bottom:12px">Top result</h3><div class="top-card ${top.type === "artist" ? "artist" : ""}" id="topCard">
        <img src="${esc(top.thumb)}" alt="" referrerpolicy="no-referrer"><h2>${esc(top.title)}</h2><p>${esc(top.type === "track" ? top.artist : top.sub || top.type)}</p>
        <div class="btn-row"><button class="btn primary" id="topPlay">${icon("play")}<span>Play</span></button>${top.type === "track" ? `<button class="btn ghost" id="topDl">${icon("download")}<span>Download</span></button>` : ""}</div></div></div>` : ""}
      <div style="min-width:0"><h3 style="font-size:19px;font-weight:720;margin-bottom:6px">Songs</h3><div id="songList">${trackRows(d.songs.slice(0, 6), { numbered: false })}</div></div>
    </div>
    ${shelf("Videos", d.videos)}${shelf("Albums", d.albums)}${shelf("Artists", d.artists)}${shelf("Playlists", d.playlists)}
    ${d.songs.length > 6 ? `<div class="shelf"><h3>More songs</h3><div id="moreSongs">${trackRows(d.songs.slice(6), { numbered: false })}</div></div>` : ""}`;
  bindTracks($("#songList"), d.songs.slice(0, 6));
  if ($("#moreSongs")) bindTracks($("#moreSongs"), d.songs.slice(6));
  bindCards(body, cards);
  if (top) {
    $("#topPlay").addEventListener("click", () => top.type === "track" ? playTrack(top) : openCollection(top, true));
    if ($("#topDl")) $("#topDl").addEventListener("click", () => downloadSong(top));
    $("#topCard").addEventListener("click", (e) => { if (!e.target.closest("button") && top.type !== "track") openCollection(top); });
  }
}

async function openCollection(c, autoplay) {
  go("music");
  MUSIC.view = "coll:" + c.id;
  const body = $("#musicBody");
  body.innerHTML = `<div class="coll-head"><div class="skel" style="width:200px;height:200px;border-radius:14px"></div><div style="flex:1"><div class="skel" style="height:30px;width:60%"></div><div class="skel" style="height:14px;width:30%;margin-top:12px"></div></div></div>${musicSkel()}`;
  const r = await api().music_collection(c.type, c.id);
  if (MUSIC.view !== "coll:" + c.id) return;
  if (!r.ok) { body.innerHTML = musicError(r.error); return; }
  const d = r.data;
  const albums = (d.albums || []).filter((x) => x && x.id);
  body.innerHTML = `<button class="watch-back" id="mBack">${icon("chevron-left")}Back</button>
    <div class="coll-head ${d.artist ? "artist" : ""}"><img src="${esc(d.thumb || c.thumb)}" alt="" referrerpolicy="no-referrer">
      <div style="min-width:0"><div class="kind">${d.artist ? "Artist" : c.type === "album" ? "Album" : "Playlist"}</div><h1>${esc(d.title || c.title)}</h1><p>${esc(d.sub || "")}</p>
      <div class="btn-row"><button class="btn primary" id="cPlay">${icon("play")}<span>Play</span></button><button class="btn ghost" id="cShuffle">${icon("shuffle")}<span>Shuffle</span></button>
      <button class="btn ghost" id="cDl">${icon("download")}<span>Download all</span></button></div></div></div>
    ${d.tracks.length ? trackRows(d.tracks) : `<p class="muted">No songs found.</p>`}
    ${albums.length ? `<div class="shelf"><h3>Albums and singles</h3><div class="shelf-row">${albums.map(mcard).join("")}</div></div>` : ""}`;
  $("#mBack").addEventListener("click", () => (MUSIC.lastSearch ? musicSearch(MUSIC.lastSearch) : musicHome()));
  bindTracks(body, d.tracks);
  bindCards(body, albums);
  $("#cPlay").addEventListener("click", () => d.tracks.length && playQueue(d.tracks, 0));
  $("#cShuffle").addEventListener("click", () => { if (!d.tracks.length) return; NP.shuffle = true; $("#nbShuffle").classList.add("on"); playQueue(d.tracks, Math.floor(Math.random() * d.tracks.length)); });
  $("#cDl").addEventListener("click", async () => {
    if (!await confirmSheet(`Download ${d.tracks.length} songs?`, `Each song is saved as ${(state.settings.audio_format || "mp3").toUpperCase()} with cover art.`, "Download all")) return;
    const s = state.settings;
    await api().download_many(d.tracks.map((t) => ({ url: `https://music.youtube.com/watch?v=${t.id}`, title: t.artist ? `${t.artist} - ${t.title}` : t.title,
      thumb: t.thumb, uploader: t.artist, kind: "audio", label: (s.audio_format || "mp3").toUpperCase() })));
    toast(`Added ${d.tracks.length} songs`); pollJobs();
  });
  if (autoplay && d.tracks.length) playQueue(d.tracks, 0);
}

/* ---------- Spotify ---------- */
async function openSpotify(url, target) {
  target.innerHTML = skeletonCard();
  const r = await api().spotify(url);
  if (!r.ok) { target.innerHTML = `<div class="card error-card"><div class="e-ico">${icon("circle-alert")}</div><div><h4>Couldn't read that Spotify link</h4><p>${esc(r.error)}</p></div></div>`; return; }
  renderSpotify(r.data, target);
}
function renderSpotify(d, target) {
  const tracks = d.tracks.map((t) => ({ ...t, spotify: true }));
  target.innerHTML = `<div class="card" style="padding:20px;animation:pop .4s var(--spring)">
    <div class="spotify-note"><img src="logos/spotify.svg" alt="">Spotify audio is DRM-locked for every app, so these songs play and download from YouTube Music, in the best audio quality it has.</div>
    <div class="coll-head" style="margin-top:0"><img src="${esc(d.thumb)}" alt="" referrerpolicy="no-referrer" style="width:150px;height:150px">
      <div><div class="kind">Spotify ${esc(d.kind)}</div><h1 style="font-size:28px">${esc(d.title)}</h1><p>${esc(d.sub || "")} · ${tracks.length} song${tracks.length === 1 ? "" : "s"}</p>
      <div class="btn-row"><button class="btn primary" id="spPlay">${icon("play")}<span>Play</span></button><button class="btn ghost" id="spDl">${icon("download")}<span>Download ${tracks.length > 1 ? "all" : ""}</span></button></div></div></div>
    <div id="spList">${trackRows(tracks)}</div></div>`;
  bindTracks($("#spList", target), tracks);
  $("#spPlay", target).addEventListener("click", () => playQueue(tracks, 0, { radio: tracks.length === 1 }));
  $("#spDl", target).addEventListener("click", async () => {
    toast(`Matching ${tracks.length} song${tracks.length > 1 ? "s" : ""} on YouTube Music…`, "info");
    for (const t of tracks) await downloadSong(t);
  });
}

function setupMusic() {
  $("#mSearchForm").addEventListener("submit", (e) => { e.preventDefault(); MUSIC.lastSearch = $("#mSearch").value.trim(); musicSearch(MUSIC.lastSearch); });
  $("#mHomeBtn").addEventListener("click", () => { MUSIC.lastSearch = ""; $("#mSearch").value = ""; musicHome(); });
}

/* ================================================================== LIBRARY / VIDEO VIEWER */
const LIB = { filter: "all", items: [], q: "" };
async function renderLibrary() {
  $("#setLocalMusic").checked = !!state.settings.local_music;
  const list = $("#libList");
  if (!LIB.items.length) list.innerHTML = `<div class="placeholder"><div class="big-ico">${icon("loader-circle", "spin")}</div></div>`;
  LIB.items = await api().library();
  drawLibrary();
}
function drawLibrary() {
  const list = $("#libList"), q = LIB.q.toLowerCase();
  const items = LIB.items.filter((f) => (LIB.filter === "all" || (LIB.filter === "audio") === f.audio) && (!q || f.name.toLowerCase().includes(q)));
  if (!items.length) {
    list.innerHTML = `<div class="placeholder"><div class="big-ico">${icon("square-play")}</div><h4>${LIB.items.length ? "No matches" : "Nothing downloaded yet"}</h4><p>Downloaded files show up here. You can also open any media file from your PC.</p></div>`;
    return;
  }
  const jobThumb = new Map(allItems().filter((j) => j.filepath).map((j) => [j.filepath.toLowerCase(), j.thumb]));
  list.innerHTML = items.map((f, i) => {
    const th = jobThumb.get(f.path.toLowerCase()) || f.thumb;
    return `<div class="dl" data-i="${i}" data-tid="${esc(f.path)}"><div class="th"><div style="position:absolute;inset:0;display:grid;place-items:center;color:var(--muted)">${icon(f.audio ? "audio-lines" : "film")}</div>
      ${th ? `<img src="${esc(th)}" alt="" loading="lazy" referrerpolicy="no-referrer" style="position:relative" onerror="this.remove()">` : ""}
      <span class="k">${icon(f.audio ? "music" : "film")}</span></div>
      <div class="body"><div class="t">${esc(f.name)}</div><div class="s"><span class="eng">${esc(f.ext)}</span><span>${fmtSize(f.size)}</span><span>${new Date(f.mtime * 1000).toLocaleDateString()}</span></div></div>
      <div class="acts"><button class="icon-btn" data-a="play" title="Play">${icon("play")}</button><button class="icon-btn" data-a="folder" title="Show in folder">${icon("folder-open")}</button></div></div>`;
  }).join("");
  $$(".dl", list).forEach((el) => el.addEventListener("click", (e) => {
    const f = items[+el.dataset.i];
    if (e.target.closest('[data-a="folder"]')) { api().show_in_folder(f.path); return; }
    playFile(f.path, f.audio ? null : false, items.filter((x) => x.audio));
  }));
  markPlaying();
}

/** Play any local file in the app. audio files → player bar (with the rest of the folder as queue), video → viewer. */
async function playFile(path, _hint, audioSiblings) {
  const r = await api().play_local(path);
  if (!r.ok) { toast(r.error, "err"); return; }
  if (!r.video) {
    const sib = (audioSiblings && audioSiblings.length ? audioSiblings : [{ path }]).map((f) => ({ path: f.path, title: f.name || "" }));
    let i = sib.findIndex((x) => x.path === path);
    if (i < 0) { sib.unshift({ path }); i = 0; }
    playQueue(sib, i);
    return;
  }
  NP.audio.pause();
  const v = $("#viewer");
  v.hidden = false;
  v.innerHTML = `<div id="vPlayer"></div>`;
  // try real full screen straight away (needs the click that opened it); the viewer fills the window either way
  v.requestFullscreen().catch(() => {});
  const close = () => {
    if (state.viewerPlayer) state.viewerPlayer.destroy();
    state.viewerPlayer = null; v.hidden = true; v.innerHTML = "";
    document.removeEventListener("keydown", esc_);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  };
  const esc_ = (e) => { if (e.key === "Escape" && !document.fullscreenElement) close(); };
  document.addEventListener("keydown", esc_);
  state.viewerPlayer = new SyncPlayer($("#vPlayer"), { qualities: [{ label: r.height ? r.height + "p" : "Original", height: r.height || 0,
    video: r.src, duration: r.duration, reload: r.seek_reload, thumbs: r.thumbs }] });
  $("#vPlayer").insertAdjacentHTML("beforeend", `<div class="vtop"><div class="vt">${esc(r.title)}</div>
    <span class="tag">${esc((r.vcodec || "").toUpperCase())}${r.height ? " · " + r.height + "p" : ""}</span>${r.native ? "" : `<span class="tag">converted live</span>`}
    <button class="vclose" title="Close (Esc)">${icon("x")}</button></div>`);
  $(".vclose", v).addEventListener("click", close);
  state.viewerPlayer.play();
}

function setupLibrary() {
  $("#setLocalMusic").addEventListener("change", async (e) => { await save({ local_music: e.target.checked }); LIB.items = []; renderLibrary(); });
  $$("#libFilter button").forEach((b) => b.addEventListener("click", () => { LIB.filter = b.dataset.v; $$("#libFilter button").forEach((x) => x.classList.toggle("active", x === b)); drawLibrary(); }));
  $("#libSearch").addEventListener("input", (e) => { LIB.q = e.target.value; drawLibrary(); });
  $("#openMediaBtn").addEventListener("click", async () => {
    const files = await api().open_media_file();
    if (!files.length) return;
    if (files.length === 1) { playFile(files[0]); return; }
    playQueue(files.map((p) => ({ path: p, title: p.split(/[\\/]/).pop().replace(/\.[^.]+$/, "") })), 0);
  });
}

/* ================================================================== HOOKS INTO app.js */
TITLES.music = "Music";
TITLES.library = "Player";
const _go = go;
go = function (page) {
  _go(page);
  if (page === "music" && MUSIC.view === "home" && !$("#musicBody").innerHTML) musicHome();
  if (page === "library") renderLibrary();
};
// Downloads "Play" opens in the built-in player instead of the Windows default app
const _onDl = onDlAction;
onDlAction = async function (e, el) {
  const b = e.target.closest("[data-a]"), j = el._job;
  if ((b && b.dataset.a === "open") || (!b && j.status === "done")) { playFile(j.filepath); return; }
  return _onDl(e, el);
};
const _renderRecent = renderRecent;
renderRecent = function (force) {
  _renderRecent(force);
  $$("#recentRow .vcard").forEach((c) => {
    if (c._hooked) return;
    c._hooked = true;
    c.addEventListener("click", (e) => {
      const act = e.target.closest("[data-act]");
      if (act && act.dataset.act === "folder") return;
      e.stopImmediatePropagation();
      const done = allItems().filter((j) => j.status === "done").slice(0, 4);
      const j = done[+c.dataset.i];
      if (j) playFile(j.filepath);
    }, true);
  });
};
// Spotify links pasted on the Download page
const _analyze = analyze;
analyze = async function (url) {
  if (/open\.spotify\.com\//.test(url || "")) { go("home"); $("#recentWrap").hidden = true; state.cur = { url }; openSpotify(url.trim(), $("#result")); return; }
  return _analyze(url);
};
document.addEventListener("DOMContentLoaded", () => { setupNowbar(); setupMusic(); setupLibrary(); hydrate(); });
