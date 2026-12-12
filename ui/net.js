/* Tor (free IP hiding) and in-app sign-in. */
"use strict";

const TOR = { timer: null, realIp: null };

async function torRefresh() {
  const s = await api().tor_status();
  const on = s.status === "on", busy = s.status === "connecting";
  $("#setTor").checked = on || busy;
  $("#torInfo").hidden = s.status === "off";
  $("#torBarWrap").hidden = !busy;
  $("#torNewId").hidden = !on;
  $("#torBar").style.width = (s.progress || 0) + "%";
  $("#torTitle").textContent = on ? "Connected to Tor" : busy ? `Connecting… ${s.progress || 0}%` : s.status === "error" ? "Couldn't connect" : "";
  $("#torIp").textContent = on
    ? (s.ip ? `Sites now see ${s.ip} instead of ${TOR.realIp || "your IP"}${s.is_tor ? " · verified by the Tor Project" : ""}` : "Checking your new IP…")
    : busy ? (s.summary || "Starting Tor") : (s.error || "");
  if (on && s.method) $("#torTitle").textContent += s.method === "direct" ? "" : ` · via ${s.method}`;
  $("#setKill").checked = state.settings.tor_killswitch !== false;
  secRefresh(s);
  const pill = $("#torPill");
  if (pill) { pill.hidden = !on && !busy; pill.classList.toggle("busy", busy); pill.title = on ? `Tor on · IP ${s.ip || "hidden"}` : "Tor connecting"; }
  clearTimeout(TOR.timer);
  if (busy || (on && !s.ip)) TOR.timer = setTimeout(torRefresh, 1000);
  return s;
}

function secRefresh(t) {
  const s = state.settings, items = [];
  items.push(t.status === "on" ? (t.ui_tor ? "Tor on for everything" : "Tor on (restart to cover pictures too)") : t.killswitch ? "Kill switch is holding traffic until Tor connects" : "Tor off: sites can see your IP");
  if (s.browser_trackers) items.push("trackers blocked");
  if (s.browser_fingerprint) items.push("fingerprint hidden");
  if (s.browser_https_only) items.push("HTTPS only");
  if (s.block_adult) items.push("adult sites blocked");
  $("#secStatus").textContent = items.join(" · ");
}

async function signRefresh() {
  const s = await api().sign_in_status();
  $("#signOutBtn").hidden = !s.signed;
  $("#signInBtn").textContent = s.signed ? "Add account…" : "Sign in…";
  $("#signSub").textContent = s.signed ? `Signed in: ${s.sites.join(", ")}. Downloads use these logins.`
    : "For private, age-restricted or members-only videos. Chrome and Edge lock their saved logins, so you sign in once inside Downloader instead.";
}

document.addEventListener("DOMContentLoaded", () => {
  // tiny Tor badge in the title bar
  $(".tb-right").insertAdjacentHTML("afterbegin", `<button class="tor-pill" id="torPill" hidden title="Tor">${icon("globe-lock")}<span>Tor</span></button>`);
  $("#torPill").addEventListener("click", () => go("settings"));
  $("#setTor").addEventListener("change", async (e) => {
    if (e.target.checked && !TOR.realIp) TOR.realIp = await api().tor_real_ip();
    const r = await api().tor_set(e.target.checked);
    torRefresh();
    if (r.restart && await confirmSheet(e.target.checked ? "Restart to finish turning on Tor?" : "Restart to finish turning off Tor?",
        e.target.checked ? "Downloads, music and the browser use Tor right away. After a restart, every picture and preview in the app goes through Tor too, so nothing reveals your IP."
                         : "Pictures in the app still go through Tor until you restart.", "Restart now")) api().restart();
  });
  $("#setKill").addEventListener("change", async (e) => { await save({ tor_killswitch: e.target.checked }); torRefresh(); });
  $("#wipeBtn").addEventListener("click", async () => {
    if (!await confirmSheet("Wipe your traces?", "Deletes download and play history, sign-ins, browser history, cookies and caches. Downloaded files and Favourites are kept.", "Wipe")) return;
    await api().wipe(); applySettings(await api().get_settings()); pollJobs(); signRefresh(); toast("Traces wiped");
  });
  $("#torNewId").addEventListener("click", async () => { await api().tor_new_identity(); toast("New Tor identity: you now have a different IP", "ok"); torRefresh(); });
  $("#setBridges").addEventListener("change", async (e) => {
    await save({ tor_bridges: e.target.value });
    if ($("#setTor").checked) { await api().tor_set(false); await api().tor_set(true); torRefresh(); }
  });
  $("#signInBtn").addEventListener("click", async () => {
    const r = await api().sign_in();
    if (r.ok) toast("Sign in to YouTube (or any site) in the window that opened. Close it when you're done.", "info", 5000);
    setTimeout(signRefresh, 8000);
  });
  $("#signOutBtn").addEventListener("click", async () => {
    if (!await confirmSheet("Sign out everywhere?", "Removes the logins saved inside Downloader.", "Sign out")) return;
    await api().sign_out(); applySettings(await api().get_settings()); signRefresh(); toast("Signed out");
  });
});
window.addEventListener("pywebviewready", async () => {
  const s = await api().get_settings();
  $("#setBridges").value = s.tor_bridges || "";
  torRefresh();
  signRefresh();
  window.addEventListener("focus", signRefresh);
});
