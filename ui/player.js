/* Ad-free player. Plays streams through the app's local proxy.
   HD streams on YouTube come as separate video + audio, so an <audio> element is kept
   in sync with the <video>. */
"use strict";

class SyncPlayer {
  constructor(root, { qualities = [], poster = "", preferred = 1080, onError } = {}) {
    this.root = root;
    this.qs = qualities;
    this.onError = onError;
    this.q = qualities.find((q) => q.height <= preferred) || qualities[qualities.length - 1];
    this.speed = 1;
    root.classList.add("player", "paused");
    root.tabIndex = 0;
    root.innerHTML = `
      <video playsinline preload="metadata"></video>
      ${poster ? `<img class="poster" src="${poster}" referrerpolicy="no-referrer" alt="">` : ""}
      <div class="spinner"></div>
      <button class="big-play">${icon("play")}</button>
      <div class="ctrl">
        <div class="seek"><div class="track"><div class="buf"></div><div class="fill"></div><div class="knob"></div></div><div class="hovert"></div></div>
        <div class="crow">
          <button class="cb fillico" data-c="play" title="Play (k)">${icon("play")}</button>
          <button class="cb" data-c="back" title="Back 10s (j)">${icon("rotate-ccw")}</button>
          <button class="cb" data-c="fwd" title="Forward 10s (l)">${icon("rotate-cw")}</button>
          <div class="vol-wrap"><button class="cb" data-c="mute" title="Mute (m)">${icon("volume-2")}</button><div class="vol"><input type="range" min="0" max="1" step="0.02" value="1"></div></div>
          <span class="ctime">0:00 / 0:00</span>
          <div class="spacer"></div>
          <button class="qbtn" data-c="quality" title="Quality">${this.q ? this.q.label : "Auto"}</button>
          <button class="cb" data-c="pip" title="Picture in picture">${icon("picture-in-picture-2")}</button>
          <button class="cb" data-c="fs" title="Full screen (f)">${icon("maximize")}</button>
        </div>
      </div>`;
    this.v = root.querySelector("video");
    this.a = new Audio();
    this.a.preload = "auto";
    this.$ = (s) => root.querySelector(s);
    this._bind();
    if (this.q) this._load(this.q, 0, false);
  }

  get synced() { return !!(this.q && this.q.sync && this.q.audio); }

  _load(q, t, play) {
    this.q = q;
    this.offset = 0;
    this.$(".qbtn").textContent = q.label;
    this.$(".qbtn").hidden = this.qs.length < 2 && !q.label;
    this.v.src = q.video;
    this.v.muted = this.synced;
    if (this.synced) { this.a.src = q.audio; this.a.currentTime = t; } else { this.a.removeAttribute("src"); this.a.load(); }
    this.v.currentTime = t;
    this.v.playbackRate = this.a.playbackRate = this.speed;
    if (play) this.play();
  }

  play() {
    this.root.classList.add("started");
    this.wantPlay = true;
    if (window.NP && !NP.audio.paused) NP.audio.pause();
    const poster = this.$(".poster");
    if (poster) poster.style.opacity = 0;
    const p = this.v.play();
    if (p) p.catch(() => {});
  }
  pause() { this.wantPlay = false; this.v.pause(); this.a.pause(); }
  toggle() { this.v.paused ? this.play() : this.pause(); }
  get duration() { return this.q && this.q.duration ? this.q.duration : (this.v.duration || 0); }
  get time() { return (this.offset || 0) + this.v.currentTime; }
  seek(t) {
    t = Math.max(0, Math.min(t, this.duration - 0.2));
    if (this.q && this.q.reload) {           // live FFmpeg conversion: restart at t
      this.offset = t;
      const playing = this.wantPlay;
      this.v.src = this.q.video + (this.q.video.includes("?") ? "&" : "?") + "t=" + t.toFixed(2);
      if (playing) this.play();
      return;
    }
    this.v.currentTime = t;
    if (this.synced) this.a.currentTime = t;
  }
  destroy() {
    this.pause();
    clearInterval(this._iv);
    this.v.removeAttribute("src"); this.v.load();
    this.a.removeAttribute("src"); this.a.load();
    if (this._pv) { this._pv.removeAttribute("src"); this._pv.load(); }
    document.removeEventListener("keydown", this._key);
    document.removeEventListener("fullscreenchange", this._fsc);
  }

  _bind() {
    const v = this.v, a = this.a, r = this.root;
    const setIcon = (sel, name) => { const b = this.$(sel); if (b) b.innerHTML = icon(name); };
    /* Sync rules (the old version re-seeked audio on every "playing" event, which made the audio
       buffer, which paused the video, which fired "playing" again: an endless play/stop loop).
       Now the video is the clock. Audio follows it and is only seeked when the drift is big. The
       video is only held back while audio is really starving. */
    const audioReady = () => a.readyState >= 3;
    v.addEventListener("play", () => {
      r.classList.remove("paused"); setIcon('[data-c="play"]', "pause");
      if (this.synced) { if (Math.abs(a.currentTime - v.currentTime) > 0.3) a.currentTime = v.currentTime; a.play().catch(() => {}); }
    });
    v.addEventListener("pause", () => {
      r.classList.add("paused"); setIcon('[data-c="play"]', "play");
      if (this.synced && !this._holding) a.pause();
    });
    v.addEventListener("waiting", () => { r.classList.add("buffering"); if (this.synced) a.pause(); });
    v.addEventListener("playing", () => {
      r.classList.remove("buffering");
      if (this.synced && a.paused && this.wantPlay) a.play().catch(() => {});
    });
    v.addEventListener("canplay", () => r.classList.remove("buffering"));
    v.addEventListener("seeked", () => { if (this.synced && Math.abs(a.currentTime - v.currentTime) > 0.15) a.currentTime = v.currentTime; });
    v.addEventListener("ended", () => { a.pause(); this.wantPlay = false; });
    v.addEventListener("timeupdate", () => this._time());
    v.addEventListener("progress", () => this._time());
    v.addEventListener("error", () => {
      if (!v.getAttribute("src")) return;
      const i = this.qs.indexOf(this.q);
      if (i >= 0 && i < this.qs.length - 1) { const t = v.currentTime; this._load(this.qs[i + 1], t, this.wantPlay); return; }
      r.insertAdjacentHTML("beforeend", `<div class="err">This video can't be played in the app. You can still download it.</div>`);
      if (this.onError) this.onError();
    });
    // audio starving: hold the video until audio has data again (no seeking, so no loop)
    a.addEventListener("waiting", () => {
      if (!this.synced || v.paused || !this.wantPlay) return;
      this._holding = true; r.classList.add("buffering"); v.pause();
    });
    const release = () => {
      if (!this._holding || !audioReady()) return;
      this._holding = false; r.classList.remove("buffering");
      if (this.wantPlay) v.play().catch(() => {});
    };
    a.addEventListener("canplay", release);
    a.addEventListener("playing", release);
    // gentle drift correction: nudge the audio speed, only seek if more than 1s off
    this._iv = setInterval(() => {
      if (!this.synced || v.paused || v.seeking || a.seeking || a.paused) return;
      const d = a.currentTime - v.currentTime;
      if (Math.abs(d) > 1) a.currentTime = v.currentTime;
      else if (Math.abs(d) > 0.08) a.playbackRate = this.speed * (d > 0 ? 0.95 : 1.05);
      else if (a.playbackRate !== this.speed) a.playbackRate = this.speed;
    }, 500);

    this.$(".big-play").addEventListener("click", () => this.play());
    v.addEventListener("click", () => this.toggle());
    v.addEventListener("dblclick", () => this.fullscreen());
    r.querySelector(".ctrl").addEventListener("click", (e) => {
      const b = e.target.closest("[data-c]");
      if (!b) return;
      const c = b.dataset.c;
      if (c === "play") this.toggle();
      else if (c === "back") this.seek(this.time - 10);
      else if (c === "fwd") this.seek(this.time + 10);
      else if (c === "mute") this.mute();
      else if (c === "fs") this.fullscreen();
      else if (c === "pip") { if (document.pictureInPictureElement) document.exitPictureInPicture(); else v.requestPictureInPicture().catch(() => {}); }
      else if (c === "quality") this._menu();
    });
    const vol = this.$(".vol input");
    vol.addEventListener("input", () => this._setVol(+vol.value));
    const seek = this.$(".seek");
    const pos = (e) => { const b = seek.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)); };
    // hover preview: frame + time above the seek bar
    const h = this.$(".hovert");
    h.innerHTML = `<canvas width="192" height="108"></canvas><img alt=""><span></span>`;
    const cv = h.querySelector("canvas"), img = h.querySelector("img"), lbl = h.querySelector("span");
    const ctx = cv.getContext("2d");
    const pv = document.createElement("video");
    pv.muted = true; pv.preload = "metadata"; pv.playsInline = true;
    this._pv = pv;
    let pvBusy = false, pvWant = null, imgT = 0;
    pv.addEventListener("seeked", () => {
      try { ctx.drawImage(pv, 0, 0, cv.width, cv.height); h.classList.add("has-frame"); } catch (e) { /* not ready */ }
      pvBusy = false;
      if (pvWant !== null) { const t = pvWant; pvWant = null; pvSeek(t); }
    });
    const pvSeek = (t) => {
      if (pvBusy) { pvWant = t; return; }
      pvBusy = true;
      pv.currentTime = t;
      setTimeout(() => { pvBusy = false; }, 1500);   // never get stuck on a slow seek
    };
    const preview = (t) => {
      const q = this.q;
      if (!q) return;
      if (q.thumbs && (q.reload || !q.sync)) {                 // local file: ask FFmpeg for the frame
        h.classList.add("img-frame");
        if (Date.now() - imgT > 120) { imgT = Date.now(); img.src = `${q.thumbs}?t=${Math.floor(t)}&w=240`; }
        return;
      }
      h.classList.remove("img-frame");
      if (pv.dataset.src !== q.video) { pv.dataset.src = q.video; pv.src = q.video; h.classList.remove("has-frame"); }
      pvSeek(t);
    };
    img.onload = () => h.classList.add("has-frame");
    const showHover = (p) => {
      h.style.left = Math.max(8, Math.min(92, p * 100)) + "%";
      lbl.textContent = fmtDur(p * this.duration);
      preview(p * this.duration);
    };
    seek.addEventListener("mouseenter", () => seek.classList.add("hover"));
    seek.addEventListener("mouseleave", () => { if (!this._drag) seek.classList.remove("hover"); });
    seek.addEventListener("mousemove", (e) => showHover(pos(e)));
    // drag to scrub: the picture follows the mouse while you drag
    seek.addEventListener("mousedown", (e) => {
      e.preventDefault();
      this._drag = true;
      const wasPlaying = this.wantPlay;
      const live = !(this.q && this.q.reload);   // converted files only seek when you let go
      if (live) this.v.pause();
      let last = 0;
      const show = (p) => {
        this.$(".fill").style.width = this.$(".knob").style.left = p * 100 + "%";
        this.$(".ctime").textContent = `${fmtDur(p * this.duration)} / ${fmtDur(this.duration)}`;
        showHover(p);
      };
      const move = (ev) => {
        const p = pos(ev);
        show(p);
        if (live && Date.now() - last > 90) { last = Date.now(); this.v.currentTime = p * this.duration; }
      };
      move(e);
      const up = (ev) => {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        this._drag = false;
        if (!seek.matches(":hover")) seek.classList.remove("hover");
        this.seek(pos(ev) * this.duration);
        if (wasPlaying) this.play();
      };
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    });
    let hideT;
    r.addEventListener("mousemove", () => {
      r.classList.add("show-ctrl"); r.classList.remove("hide-cursor");
      clearTimeout(hideT);
      hideT = setTimeout(() => { if (!v.paused) { r.classList.remove("show-ctrl"); r.classList.add("hide-cursor"); } }, 2200);
    });
    this._key = (e) => {
      if (!document.body.contains(r) || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      if (!r.offsetParent && !document.fullscreenElement) return;
      const k = e.key.toLowerCase();
      if (k === " " || k === "k") { e.preventDefault(); this.toggle(); }
      else if (k === "j" || k === "arrowleft") this.seek(this.time - (k === "j" ? 10 : 5));
      else if (k === "l" || k === "arrowright") this.seek(this.time + (k === "l" ? 10 : 5));
      else if (k === "m") this.mute();
      else if (k === "f") this.fullscreen();
      else if (k === "arrowup") { e.preventDefault(); this._setVol(Math.min(1, this._vol() + 0.1)); }
      else if (k === "arrowdown") { e.preventDefault(); this._setVol(Math.max(0, this._vol() - 0.1)); }
    };
    document.addEventListener("keydown", this._key);
    this._fsc = () => {
      const fs = !!document.fullscreenElement && document.fullscreenElement.contains(r);
      r.classList.toggle("fs", fs);
      this.$('[data-c="fs"]').innerHTML = icon(fs ? "minimize" : "maximize");
    };
    document.addEventListener("fullscreenchange", this._fsc);
  }

  _vol() { return this.synced ? this.a.volume : this.v.volume; }
  _setVol(x) {
    const el = this.synced ? this.a : this.v;
    el.volume = x; el.muted = x === 0;
    this.$(".vol input").value = x;
    this.$('[data-c="mute"]').innerHTML = icon(x === 0 ? "volume-x" : "volume-2");
  }
  mute() {
    const el = this.synced ? this.a : this.v;
    el.muted = !el.muted;
    this.$('[data-c="mute"]').innerHTML = icon(el.muted ? "volume-x" : "volume-2");
  }
  fullscreen() {
    const target = this.root.closest(".viewer") || this.root;
    document.fullscreenElement ? document.exitFullscreen() : target.requestFullscreen().catch(() => {});
  }

  _time() {
    const v = this.v, d = this.duration, t = this.time, off = this.offset || 0;
    this.$(".fill").style.width = d ? (t / d * 100) + "%" : 0;
    this.$(".knob").style.left = d ? (t / d * 100) + "%" : 0;
    if (v.buffered.length && d) this.$(".buf").style.width = ((off + v.buffered.end(v.buffered.length - 1)) / d * 100) + "%";
    this.$(".ctime").textContent = `${fmtDur(t)} / ${fmtDur(d)}`;
  }

  _menu() {
    const old = this.root.querySelector(".qmenu");
    if (old) { old.remove(); return; }
    const m = document.createElement("div");
    m.className = "qmenu";
    m.innerHTML = `<div class="qh">Quality</div>` + this.qs.map((q, i) => `<button data-i="${i}" class="${q === this.q ? "on" : ""}">${q.label}${q === this.q ? icon("check") : ""}</button>`).join("")
      + `<div class="qh">Speed</div>` + [0.5, 1, 1.25, 1.5, 2].map((s) => `<button data-s="${s}" class="${s === this.speed ? "on" : ""}">${s === 1 ? "Normal" : s + "×"}${s === this.speed ? icon("check") : ""}</button>`).join("");
    m.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      e.stopPropagation();
      if (b.dataset.i) {
        const q = this.qs[+b.dataset.i];
        if (q !== this.q) { const t = this.v.currentTime, playing = !this.v.paused; this._load(q, t, playing); window.app && app.savePlayerQuality(q.height); }
      } else { this.speed = +b.dataset.s; this.v.playbackRate = this.a.playbackRate = this.speed; }
      m.remove();
    });
    this.root.appendChild(m);
    setTimeout(() => document.addEventListener("click", function close(ev) { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener("click", close); } }), 0);
  }
}
