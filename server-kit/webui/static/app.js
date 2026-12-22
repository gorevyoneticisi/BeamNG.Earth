"use strict";
// The BeamNG.Earth server page: log in, server state, log and console, settings, mods (chunked uploads).

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const CHUNK = 8 * 1024 * 1024;

let logSeq = 0;
let logLoop = 0;          // a new number stops the previous loop
let statusTimer = null;
let lastStatus = null;

async function api(path, opts = {}) {
  const o = { method: opts.method || (opts.json !== undefined || opts.body !== undefined ? "POST" : "GET"),
              headers: Object.assign({ "X-BNGE": "1" }, opts.headers || {}), credentials: "same-origin" };
  if (opts.json !== undefined) {
    o.headers["Content-Type"] = "application/json";
    o.body = JSON.stringify(opts.json);
  } else if (opts.body !== undefined) {
    o.body = opts.body;
  }
  const r = await fetch(path, o);
  let data = {};
  try { data = await r.json(); } catch (e) { /* no body */ }
  if (r.status === 401 && !path.startsWith("/api/login")) {
    showView("login");
  }
  if (!r.ok) {
    const err = new Error(data.error || ("HTTP " + r.status));
    err.status = r.status;
    err.data = data;
    throw err;
  }
  return data;
}

function showView(name) {
  for (const v of ["login", "setup", "main"]) $("#view-" + v).classList.toggle("hidden", v !== name);
  if (name !== "main") {
    logLoop++;
    if (statusTimer) clearInterval(statusTimer);
    statusTimer = null;
  }
  if (name === "login") $("#login-password").focus();
  if (name === "setup") $("#setup-password").focus();
}

function setMsg(el, text, ok) {
  el.textContent = text || "";
  el.className = "msg " + (text ? (ok ? "ok" : "bad") : "");
}

function fmtBytes(n) {
  if (n >= 1e9) return (n / 1e9).toFixed(2) + " GB";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + " MB";
  if (n >= 1e3) return (n / 1e3).toFixed(0) + " KB";
  return n + " B";
}

function fmtUptime(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

// --------------------------------------------------------------------------------------------------------- session

async function boot() {
  let s;
  try {
    s = await api("/api/session");
  } catch (e) {
    document.body.textContent = "The server did not answer: " + e.message;
    return;
  }
  if (s.setup_needed) return showView("setup");
  if (!s.logged_in) return showView("login");
  enterMain();
}

$("#login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const msg = $("#login-msg");
  setMsg(msg, "");
  try {
    await api("/api/login", { json: { password: $("#login-password").value } });
    $("#login-password").value = "";
    enterMain();
  } catch (e) {
    setMsg(msg, e.message, false);
  }
});

$("#setup-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const msg = $("#setup-msg");
  const a = $("#setup-password").value, b = $("#setup-password2").value;
  if (a !== b) return setMsg(msg, "The two passwords differ.", false);
  try {
    await api("/api/setup", { json: { password: a } });
    $("#setup-password").value = $("#setup-password2").value = "";
    enterMain();
  } catch (e) {
    setMsg(msg, e.message, false);
  }
});

$("#btn-logout").addEventListener("click", async () => {
  try { await api("/api/logout", { json: {} }); } catch (e) { /* gone anyway */ }
  showView("login");
});

function enterMain() {
  showView("main");
  $("#log").textContent = "";
  logSeq = 0;
  refreshStatus();
  if (statusTimer) clearInterval(statusTimer);
  statusTimer = setInterval(refreshStatus, 3000);
  loadSettings();
  loadMods();
  runLog(++logLoop);
}

// ---------------------------------------------------------------------------------------------------------- tabs

for (const t of $$(".tab")) {
  t.addEventListener("click", () => {
    for (const o of $$(".tab")) o.classList.toggle("active", o === t);
    for (const b of $$(".tab-body")) b.classList.toggle("hidden", b.id !== "tab-" + t.dataset.tab);
    if (t.dataset.tab === "mods") loadMods();
    if (t.dataset.tab === "settings") loadSettings();
    if (t.dataset.tab === "updates") loadUpdates(false);
  });
}

// -------------------------------------------------------------------------------------------------------- status

async function refreshStatus() {
  let s;
  try { s = await api("/api/status"); } catch (e) { return; }
  lastStatus = s;
  const pill = $("#state");
  if (s.running) { pill.textContent = "Running"; pill.className = "pill on"; }
  else if (s.crashed) { pill.textContent = "Stopped after repeated exits"; pill.className = "pill bad"; }
  else if (s.want) { pill.textContent = "Restarting"; pill.className = "pill"; }
  else { pill.textContent = "Stopped"; pill.className = "pill off"; }
  $("#uptime").textContent = s.running ? "up " + fmtUptime(s.uptime_s) : "";
  $("#btn-start").disabled = s.running;
  $("#btn-stop").disabled = !s.running && !s.want;
  $("#btn-restart").disabled = !s.running;

  const banners = [];
  if (!s.bundle_ready) banners.push([s.update_busy ? "Downloading the BeamNG.Earth bundle from GitHub (Updates tab)." :
    "No BeamNG.Earth bundle is installed yet. Install it in the Updates tab.", ""]);
  if (s.update_available && !s.update_busy) banners.push([`BeamNG.Earth ${s.latest_version} is available (Updates tab).`, ""]);
  if (!s.auth_key_set) banners.push(["No BeamMP AuthKey is set. Add it in Settings (get it at keymaster.beammp.com), then press Start.", ""]);
  if (s.restart_needed) banners.push(["Settings or mods changed since the server started. Restart to apply them.", ""]);
  if (s.crashed) banners.push(["The server exited 5 times in 5 minutes and was not restarted again. Read the log, fix the cause, then press Start.", "bad"]);
  const box = $("#banners");
  box.textContent = "";
  for (const [text, cls] of banners) {
    const d = document.createElement("div");
    d.className = "banner " + cls;
    d.textContent = text;
    box.appendChild(d);
  }
  $("#footer").textContent = `BeamNG.Earth ${s.version || "(unknown version)"} · game port ${s.game_port} (TCP and UDP) · ` +
    `data drive: ${fmtBytes(s.disk_free)} free of ${fmtBytes(s.disk_total)}`;
}

async function control(action, btn) {
  btn.disabled = true;
  try {
    const r = await api("/api/" + action, { json: {} });
    if (r.result === "no AuthKey") alert("Set the BeamMP AuthKey in Settings first.");
  } catch (e) {
    alert(e.message);
  }
  refreshStatus();
}
$("#btn-start").addEventListener("click", (e) => control("start", e.target));
$("#btn-stop").addEventListener("click", (e) => control("stop", e.target));
$("#btn-restart").addEventListener("click", (e) => control("restart", e.target));

// ------------------------------------------------------------------------------------------------- log, console

async function runLog(loop) {
  const pre = $("#log");
  while (loop === logLoop) {
    let r;
    try {
      r = await api(`/api/log?after=${logSeq}&wait=15`);
    } catch (e) {
      if (e.status === 401) return;
      await new Promise((res) => setTimeout(res, 3000));
      continue;
    }
    if (loop !== logLoop) return;
    if (r.seq < logSeq) logSeq = 0;      // the web UI restarted: its numbering began again
    if (r.lines.length) {
      const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
      pre.append(r.lines.map((l) => l[1]).join("\n") + "\n");
      if (pre.textContent.length > 600000) pre.textContent = pre.textContent.slice(-400000);
      if (atBottom) pre.scrollTop = pre.scrollHeight;
    }
    logSeq = r.seq;
  }
}

$("#console-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("#console-input");
  const cmd = input.value.trim();
  if (!cmd) return;
  try {
    await api("/api/console", { json: { cmd } });
    input.value = "";
  } catch (e) {
    alert(e.message);
  }
});

// ------------------------------------------------------------------------------------------------------ settings

async function loadSettings() {
  let r;
  try { r = await api("/api/settings"); } catch (e) { return; }
  const f = $("#settings-form");
  const sel = $("#weather");
  if (!sel.options.length) {
    for (const w of r.weathers) {
      const o = document.createElement("option");
      o.value = o.textContent = w;
      sel.appendChild(o);
    }
  }
  const s = r.settings;
  for (const k of ["name", "description", "max_players", "max_cars", "time", "time_speed", "weather", "share_store_mb", "share_out_kbps"]) {
    f.elements[k].value = s[k];
  }
  f.elements.autostart.checked = !!s.autostart;
  f.elements.auth_key.value = "";
  $("#auth-key").placeholder = s.auth_key_set ? "set (ends in " + s.auth_key_end + "); type a new key to replace it" : "not set";
  $("#auth-key-hint").textContent = "Kept on the server only; never shown again after saving.";
}

$("#settings-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  for (const e of $$(".err", f)) e.textContent = "";
  const body = {};
  for (const k of ["name", "description", "max_players", "max_cars", "auth_key", "time", "time_speed", "weather", "share_store_mb", "share_out_kbps"]) {
    body[k] = f.elements[k].value;
  }
  body.autostart = f.elements.autostart.checked;
  const msg = $("#settings-msg");
  try {
    await api("/api/settings", { json: body });
    setMsg(msg, lastStatus && lastStatus.running ? "Saved. Restart the server to apply." : "Saved.", true);
    loadSettings();
    refreshStatus();
  } catch (e) {
    if (e.data && e.data.errors) {
      for (const [k, v] of Object.entries(e.data.errors)) {
        const el = $(`.err[data-for="${k}"]`, f);
        if (el) el.textContent = v;
      }
      setMsg(msg, "Not saved: fix the marked fields.", false);
    } else {
      setMsg(msg, e.message, false);
    }
  }
});

// ---------------------------------------------------------------------------------------------------------- mods

async function loadMods() {
  let r;
  try { r = await api("/api/mods"); } catch (e) { return; }
  const tb = $("#mods tbody");
  tb.textContent = "";
  for (const m of r.mods) {
    const tr = document.createElement("tr");
    tr.className = m.enabled ? "" : "off";
    const name = document.createElement("td");
    name.textContent = m.builtin ? m.name + " (BeamNG.Earth, comes with the image)" : m.name;
    const size = document.createElement("td");
    size.textContent = fmtBytes(m.size);
    const state = document.createElement("td");
    state.textContent = m.enabled ? "On" : "Off";
    const act = document.createElement("td");
    act.className = "actions";
    if (!m.builtin) {
      const tog = document.createElement("button");
      tog.className = "secondary";
      tog.textContent = m.enabled ? "Turn off" : "Turn on";
      tog.addEventListener("click", async () => {
        try { await api("/api/mods/toggle", { json: { name: m.name, enabled: !m.enabled } }); } catch (e) { alert(e.message); }
        loadMods(); refreshStatus();
      });
      const del = document.createElement("button");
      del.className = "danger";
      del.textContent = "Delete";
      del.addEventListener("click", async () => {
        if (!confirm(`Delete ${m.name} from the server? This cannot be undone.`)) return;
        try { await api("/api/mods/delete", { json: { name: m.name } }); } catch (e) { alert(e.message); }
        loadMods(); refreshStatus();
      });
      act.append(tog, del);
    }
    tr.append(name, size, state, act);
    tb.appendChild(tr);
  }
}

const drop = $("#drop");
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  queueFiles(Array.from(e.dataTransfer.files));
});
$("#file-input").addEventListener("change", (e) => { queueFiles(Array.from(e.target.files)); e.target.value = ""; });

let uploadChain = Promise.resolve();

function queueFiles(files) {
  for (const f of files) {
    const row = document.createElement("div");
    row.className = "upload";
    const label = document.createElement("div");
    const bar = document.createElement("div");
    bar.className = "bar";
    const fill = document.createElement("div");
    bar.appendChild(fill);
    row.append(label, bar);
    $("#uploads").appendChild(row);
    if (!/\.zip$/i.test(f.name)) {
      label.textContent = `${f.name}: not a .zip file, skipped`;
      continue;
    }
    label.textContent = `${f.name}: waiting`;
    uploadChain = uploadChain.then(() => uploadOne(f, label, fill)).catch(() => {});
  }
}

async function uploadOne(file, label, fill) {
  let offset = 0, replace = false;
  const total = file.size;
  while (offset < total || total === 0) {
    if (total === 0) { label.textContent = `${file.name}: empty file, skipped`; return; }
    const end = Math.min(offset + CHUNK, total);
    const q = `name=${encodeURIComponent(file.name)}&offset=${offset}&total=${total}${replace ? "&replace=1" : ""}`;
    try {
      const r = await api("/api/upload?" + q, { body: file.slice(offset, end), headers: { "Content-Type": "application/octet-stream" } });
      offset = r.have;
      fill.style.width = (100 * offset / total).toFixed(1) + "%";
      label.textContent = `${file.name}: ${fmtBytes(offset)} of ${fmtBytes(total)}`;
      if (r.done) break;
    } catch (e) {
      if (e.status === 409 && e.data && typeof e.data.have === "number") { offset = e.data.have; continue; }
      if (e.status === 409 && offset === 0 && !replace) {
        if (confirm(`${file.name} is already on the server. Replace it?`)) { replace = true; continue; }
        label.textContent = `${file.name}: kept the existing file`;
        return;
      }
      label.textContent = `${file.name}: failed: ${e.message}`;
      return;
    }
  }
  label.textContent = `${file.name}: uploaded (${fmtBytes(total)}). Restart the server to send it to players.`;
  loadMods();
  refreshStatus();
}

// ------------------------------------------------------------------------------------------------------- updates

let updatePoll = null;
let panelVersion = null;

async function loadUpdates(refresh) {
  let r;
  try { r = await api("/api/updates" + (refresh ? "?refresh=1" : "")); } catch (e) { setMsg($("#up-msg"), e.message, false); return; }
  if (panelVersion !== null && r.panel !== panelVersion) { location.reload(); return; }    // (the panel was updated)
  panelVersion = r.panel;
  $("#up-image").classList.toggle("hidden", !r.image_old);
  $("#up-repo").textContent = r.repo;
  $("#up-current").textContent = r.current || "none";
  $("#up-installed").textContent = r.installed ? `(${r.installed.tag || ""}, installed ${new Date(r.installed.installed_at * 1000).toLocaleString()})` : "";
  const l = r.latest;
  $("#up-latest").textContent = l ? l.version : (r.error ? "unknown" : "not checked yet");
  $("#up-published").textContent = l && l.published ? `(published ${new Date(l.published).toLocaleString()}, ${fmtBytes(l.size || 0)})` : "";
  const notes = $("#up-notes");
  notes.textContent = l && l.notes ? l.notes : "";
  notes.classList.toggle("hidden", !(l && l.notes));
  const page = $("#up-page");
  page.href = (l && l.page) || (r.installed && r.installed.page) || `https://github.com/${r.repo}/releases`;
  const job = r.job;
  const busy = job && !["done", "failed"].includes(job.phase);
  const btn = $("#up-install");
  btn.disabled = busy || !l;
  btn.textContent = r.available ? `Install ${l.version}` : (l ? `Reinstall ${l.version}` : "Install");
  const bar = $("#up-bar");
  bar.classList.toggle("hidden", !busy);
  if (busy) {
    $("div", bar).style.width = job.total ? (100 * job.done / job.total).toFixed(1) + "%" : "5%";
    setMsg($("#up-msg"), `${job.phase} ${job.version || ""} ${job.total ? fmtBytes(job.done) + " of " + fmtBytes(job.total) : ""}`, true);
  } else if (job && job.phase === "failed") {
    setMsg($("#up-msg"), "Update failed: " + job.error, false);
  } else if (job && job.phase === "done") {
    setMsg($("#up-msg"), `Installed ${job.version}.`, true);
  } else if (r.error) {
    setMsg($("#up-msg"), r.error, false);
  } else {
    setMsg($("#up-msg"), r.available ? "An update is available." : "Up to date.", true);
  }
  if (busy && !updatePoll) updatePoll = setInterval(() => loadUpdates(false), 1500);
  if (!busy && updatePoll) { clearInterval(updatePoll); updatePoll = null; refreshStatus(); }
}

$("#up-check").addEventListener("click", () => loadUpdates(true));
$("#up-install").addEventListener("click", async () => {
  if (lastStatus && lastStatus.running && !confirm("Installing restarts the server and disconnects the players. Continue?")) return;
  try { await api("/api/updates/install", { json: {} }); } catch (e) { setMsg($("#up-msg"), e.message, false); return; }
  loadUpdates(false);
});

// ------------------------------------------------------------------------------------------------------ password

$("#password-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const msg = $("#password-msg");
  try {
    await api("/api/password", { json: { old: $("#pw-old").value, new: $("#pw-new").value } });
    $("#pw-old").value = $("#pw-new").value = "";
    setMsg(msg, "Password changed.", true);
  } catch (e) {
    setMsg(msg, e.message, false);
  }
});

boot();
