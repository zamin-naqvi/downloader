/* Search suggestions (autocomplete) for the YouTube, SoundCloud and Music search boxes. */
"use strict";

function attachSuggest(input, getSource, onPick) {
  const box = document.createElement("div");
  box.className = "suggest";
  box.hidden = true;
  document.body.appendChild(box);
  let items = [], sel = -1, seq = 0, timer = null;
  const place = () => {
    const r = input.closest("form").getBoundingClientRect();
    Object.assign(box.style, { left: r.left + "px", top: r.bottom + 6 + "px", width: r.width + "px" });
  };
  const draw = () => {
    box.innerHTML = items.map((t, i) => `<button type="button" class="sg ${i === sel ? "on" : ""}" data-i="${i}">${icon("search")}<span>${esc(t)}</span>${icon("arrow-up-left")}</button>`).join("");
    box.hidden = !items.length;
    if (items.length) place();
  };
  const close = () => { items = []; sel = -1; box.hidden = true; };
  const pick = (t) => { input.value = t; close(); onPick(t); };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (!q || /^https?:\/\//.test(q)) { close(); return; }
    const my = ++seq;
    timer = setTimeout(async () => {
      const res = await api().suggest(q, getSource());
      if (my !== seq || document.activeElement !== input) return;
      items = res; sel = -1; draw();
    }, 140);
  });
  input.addEventListener("keydown", (e) => {
    if (box.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (e.key === "ArrowDown") sel = sel + 1 >= items.length ? -1 : sel + 1;
      else sel = sel - 1 < -1 ? items.length - 1 : sel - 1;
      if (sel >= 0) input.value = items[sel];
      draw();
    } else if (e.key === "Escape") { close(); }
    else if (e.key === "Enter") { seq++; close(); }
  });
  input.addEventListener("blur", () => setTimeout(close, 150));
  box.addEventListener("mousedown", (e) => {
    const b = e.target.closest(".sg");
    if (!b) return;
    e.preventDefault();
    const t = items[+b.dataset.i];
    if (e.target.closest(".ico:last-child")) { input.value = t + " "; input.focus(); input.dispatchEvent(new Event("input")); return; }
    pick(t);
  });
  addEventListener("resize", () => { if (!box.hidden) place(); });
}

document.addEventListener("DOMContentLoaded", () => {
  attachSuggest($("#searchInput"), () => state.source, () => $("#searchForm").requestSubmit());
  attachSuggest($("#mSearch"), () => "music", () => $("#mSearchForm").requestSubmit());
});
