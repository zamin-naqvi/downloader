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
  const pill = $("#torPill");
  if (pill) { pill.hidden = !on && !busy; pill.classList.toggle("busy", busy); pill.title = on ? `Tor on · IP ${s.ip || "hidden"}` : "Tor connecting"; }
  clearTimeout(TOR.timer);
  if (busy || (on && !s.ip)) TOR.timer = setTimeout(torRefresh, 1000);
  return s;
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
    await api().tor_set(e.target.checked);
    torRefresh();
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
