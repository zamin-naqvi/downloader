/* In-app updates: banner when a new GitHub release is out, download + restart. */
"use strict";

const UPD = { info: null, timer: null };

function showUpdateBar(info) {
  const bar = $("#updateBar");
  bar.hidden = false;
  bar.innerHTML = `<img src="logo.png" alt=""><div class="ub-text"><b>Downloader ${esc(info.latest)} is available</b><span>You have ${esc(info.current)}</span></div>
    <button class="btn ghost sm" id="ubNotes">What's new</button>
    <button class="btn primary sm" id="ubGo">${info.can_install ? "Update now" : "Get it"}</button>
    <button class="icon-btn" id="ubX" title="Later">${icon("x")}</button>`;
  hydrate(bar);
  $("#ubX").onclick = () => { bar.hidden = true; };
  $("#ubNotes").onclick = () => sheet(`<h3>What's new in ${esc(info.latest)}</h3><div class="notes">${esc(info.notes || "Bug fixes and improvements.")}</div>
    <div class="acts"><button class="btn ghost" data-r="0">Later</button><button class="btn primary" data-r="1">Update</button></div>`, true).then((ok) => ok && $("#ubGo").click());
  $("#ubGo").onclick = () => installUpdate(info);
}

async function installUpdate(info) {
  if (!info.can_install) { api().open_url(info.url); return; }
  const r = await api().update_install();
  if (!r.ok) { toast(r.error, "err", 4000); return; }
  const bar = $("#updateBar");
  bar.innerHTML = `<img src="logo.png" alt=""><div class="ub-text"><b>Downloading ${esc(info.latest)}…</b><div class="bar"><i id="ubProg"></i></div></div>`;
  clearInterval(UPD.timer);
  UPD.timer = setInterval(async () => {
    const s = await api().update_state();
    if (s.status === "downloading") $("#ubProg").style.width = s.progress + "%";
    else if (s.status === "ready") {
      clearInterval(UPD.timer);
      bar.innerHTML = `<img src="logo.png" alt=""><div class="ub-text"><b>Update ready</b><span>Restart to finish installing ${esc(info.latest)}</span></div>
        <button class="btn primary sm" id="ubRestart">Restart now</button>`;
      $("#ubRestart").onclick = async () => {
        if (activeCount() && !await confirmSheet("Restart now?", "Running downloads will stop. You can resume them after the update.", "Restart")) return;
        api().update_apply();
      };
    } else if (s.status === "error") {
      clearInterval(UPD.timer);
      bar.hidden = true;
      toast("Update failed: " + s.error, "err", 5000);
    }
  }, 500);
}

async function checkUpdates(manual) {
  const btn = $("#updCheckBtn");
  if (manual) { btn.disabled = true; btn.textContent = "Checking…"; }
  const info = await api().update_check();
  if (manual) { btn.disabled = false; btn.textContent = "Check for updates"; }
  UPD.info = info;
  if (!info.ok) { $("#updSub").textContent = "Couldn't reach GitHub"; if (manual) toast("Couldn't check for updates: " + info.error, "err"); return; }
  $("#updSub").textContent = info.available ? `Version ${info.latest} is available` : `You're up to date (latest: ${info.latest})`;
  if (info.available) showUpdateBar(info);
  else if (manual) toast("You're on the latest version");
}

document.addEventListener("DOMContentLoaded", () => {
  $("#updCheckBtn").addEventListener("click", () => checkUpdates(true));
  $("#setAutoUpd").addEventListener("change", (e) => save({ auto_update: e.target.checked }));
});
window.addEventListener("pywebviewready", async () => {
  const s = await api().get_settings();
  $("#appVersion").textContent = s.version;
  $("#setAutoUpd").checked = !!s.auto_update;
  if (s.auto_update) setTimeout(() => checkUpdates(false), 4000);
});
