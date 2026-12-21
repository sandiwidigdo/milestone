"use strict";
// Milestone browser app: timelines shared by many accounts, edited together.
// Every edit is one request on one task with its version; the server answers 409 when someone else changed it first.
// A WebSocket per open timeline announces new revisions; the page then fetches only the changed rows.
(() => {
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const BLN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];
const BLN = localStorage.getItem("ms-lang") === "en" ? ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"] : BLN_ID;
const DAY = 86400000, HEAD = 40;
let RH = 22;
// display options per browser (Gantt Excel settings sheet / Gantt Studio colours)
// every colour of the app is a CSS variable --c-<key>; themes fill them, the Tampilan dialog edits each one
const COLORS = [  // [key, label, toggle in V]
  ["Bar", [["plan", "Bar PLAN"], ["prog", "Isi progres PLAN", "prog"], ["act", "Bar ACTUAL", "act"], ["base", "Bar baseline", "base"], ["par", "Bar tugas induk"], ["parprog", "Isi progres induk"],
    ["ms", "Milestone"], ["late", "Garis terlambat", "late"], ["critbar", "Tugas kritis (critical path)", "crit"], ["pline", "Progress line", "pline"], ["deadline", "Penanda deadline"], ["dep", "Panah dependency", "deps"], ["today", "Garis hari ini", "today"], ["bartext", "Teks di bar PLAN"], ["acttext", "Teks di bar ACTUAL"]]],
  ["Baris dan kalender", [["head", "Header grid"], ["headtxt", "Teks header grid"], ["nowtxt", "Teks header hari ini"], ["grid", "Garis grid"], ["row", "Baris tugas"], ["parrow", "Baris tugas induk"],
    ["actrow", "Baris ACTUAL"], ["we", "Hari non-kerja", "we"], ["hol", "Tanggal libur", "hol"], ["plantag", "Label PLAN"], ["acttag", "Label ACTUAL"], ["text", "Teks tabel"]]],
  ["Prioritas, status, aplikasi", [["p_critical", "Prioritas CRITICAL"], ["p_high", "Prioritas HIGH"], ["p_normal", "Prioritas NORMAL"], ["p_low", "Prioritas LOW"],
    ["s_done", "Status selesai"], ["s_progress", "Status berjalan"], ["s_planned", "Status belum mulai"], ["s_late", "Status terlambat"],
    ["nav", "Bar atas"], ["navtxt", "Teks bar atas"], ["accent", "Tombol utama"], ["bg", "Latar halaman"], ["card", "Latar kartu"], ["pct", "Angka progres"], ["good", "Baik"], ["warn", "Peringatan"], ["bad", "Buruk"]]],
];
const STUDIO = {plan: "#00b0f0", prog: "#0284c7", act: "#b4f244", par: "#00b0f0", parprog: "#0284c7", ms: "#f59e0b", base: "#475569", late: "#f43f5e", today: "#f43f5e",
  dep: "#64748b", bartext: "#ffffff", acttext: "#0f172a", head: "#e2e8f0", headtxt: "#334155", nowtxt: "#e11d48", grid: "#e2e8f0", row: "#ffffff", parrow: "#fdf1e4",
  actrow: "#fbfcfd", we: "#f1f5f9", hol: "#ffe4e6", plantag: "#0284c7", acttag: "#059669", text: "#0f172a", nav: "#0f172a", navtxt: "#f8fafc", accent: "#0ea5e9",
  bg: "#f8fafc", card: "#ffffff", pct: "#0284c7", good: "#059669", warn: "#d97706", bad: "#e11d48",
  critbar: "#dc2626", pline: "#dc2626", deadline: "#16a34a", p_critical: "#b91c1c", p_high: "#ef4444", p_normal: "#f97316", p_low: "#16a34a", s_done: "#10b981", s_progress: "#f59e0b", s_planned: "#00b0f0", s_late: "#ef4444"};
const THEMES = {
  studio: STUDIO,
  milestone: {...STUDIO, plan: "#38bdf8", prog: "#0369a1", act: "#10b981", par: "#d6c29a", parprog: "#a68a52", acttext: "#ffffff", head: "#0f172a", headtxt: "#cbd5e1", nowtxt: "#fca5a5", parrow: "#f5efe2", acttag: "#10b981", plantag: "#0369a1"},
  ocean: {...STUDIO, plan: "#60a5fa", prog: "#1d4ed8", act: "#2dd4bf", par: "#93c5fd", parprog: "#1e40af", ms: "#a855f7", parrow: "#eff6ff", head: "#dbeafe", plantag: "#1d4ed8", acttag: "#0d9488", accent: "#2563eb"},
  mono: {...STUDIO, plan: "#94a3b8", prog: "#334155", act: "#cbd5e1", par: "#64748b", parprog: "#1e293b", ms: "#0f172a", parrow: "#f1f5f9", plantag: "#334155", acttag: "#475569", accent: "#334155", pct: "#334155"},
};
const VDEF = {theme: "studio", colors: {...STUDIO}, rh: 22, act: true, base: true, prog: true, late: true, deps: true, today: true,
  text: "pct-name", label: "inside", tsize: 10, tchars: 50, tbold: true, we: true, hol: true, ws: 1, wn: "month", df: "short", cols: ["start", "finish", "dur", "pct"], kpis: [], actmode: "tracking", crit: false, pline: false};
let V = (() => { try { const o = JSON.parse(localStorage.getItem("ms-view") || "{}"); const cols = Array.isArray(o.cols) ? (o.cols.some((c) => ["start", "finish", "dur", "pct"].includes(c)) ? o.cols : ["start", "finish", "dur", "pct", ...o.cols]) : VDEF.cols;
    return {...VDEF, ...o, cols, colors: {...STUDIO, ...(THEMES[o.theme] || {}), ...(o.theme === "custom" ? o.colors : {})}}; } catch { return {...VDEF}; } })();
function applyView() {
  RH = +V.rh || 22; const r = document.documentElement.style; r.setProperty("--rh", RH + "px");
  for (const [k, v] of Object.entries(V.colors)) r.setProperty("--c-" + k, v);
  r.setProperty("--tsize", (+V.tsize || 10) + "px"); r.setProperty("--tweight", V.tbold ? 700 : 400);
}
applyView();
const ms = (iso) => Date.parse(iso + "T00:00:00Z");
const tgl = (iso) => { if (!iso) return "–"; const [y, m, d] = iso.split("-"); return `${+d} ${BLN[+m - 1]} ${y}`; };
const tglS = (iso) => { if (!iso) return "–"; const [y, m, d] = iso.split("-"); if (V.df === "day") return `${["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"][new Date(ms(iso)).getUTCDay()]} ${d} ${BLN[+m - 1].slice(0, 3)} ${y.slice(2)}`; return V.df === "iso" ? iso : V.df === "dmy" ? `${d}/${m}/${y}` : `${d} ${BLN[+m - 1].slice(0, 3)} ${y.slice(2)}`; };
const money = (v, cur) => (cur ?? S.tl?.currency ?? "Rp") + " " + new Intl.NumberFormat("id-ID").format(Math.round(v || 0));
const isoWeek = (d) => { const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())); const n = t.getUTCDay() || 7; t.setUTCDate(t.getUTCDate() + 4 - n); return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / DAY + 1) / 7); };
// same rule as plan.est_cost on the server: fixed cost + hourly rate of each PIC resource x work hours
function dayHours(tl) { const w = tl.workhours || {}, h = (x, d) => { const [a, b] = (x || d).split(":"); return +a + b / 60; }; return Math.max(0.5, h(w.end, "18:00") - h(w.start, "09:00")); }
function estCost(t, tl = S.tl) {
  const rates = new Map((tl.resources || []).map((r) => [r.name.toLowerCase(), +r.rate || 0]));
  const rate = (t.resource || "").split(/[,;]/).map((x) => x.trim().toLowerCase()).filter(Boolean).reduce((a, n) => a + (rates.get(n) || 0), 0);
  const hours = t.work ?? (t.milestone ? 0 : (t.duration || 0) * dayHours(tl));
  return (+t.fcost || 0) + rate * (+hours || 0);
}
const nf = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 1});
const pc = (v) => v == null ? "–" : nf.format(v) + " %";
const STATE = {late: "Terlambat", progress: "Berjalan", planned: "Belum mulai", done: "Selesai"};
const S = {me: null, tl: null, tasks: [], rev: 0, fold: new Set(), ws: null, peers: new Map(), focus: null, edit: null};

// ---- Undo / Redo (MS Project: Ctrl+Z / Ctrl+Y): records this user's own task edits, moves and new tasks ----
const UNDO = [], REDO = [];
function undoPrep(path, body, method) {  // read the old values BEFORE the request: the live update can arrive first
  if (S.undoing || !S.tl) return null;
  const m = path.match(/^\/api\/timelines\/(\d+)\/tasks(?:\/(\d+))?(\/move)?$/); if (!m || +m[1] !== S.tl.id) return null;
  let op = null;
  if (method === "PATCH" && m[2] && body?.fields) {
    const t = S.tasks.find((x) => x.id === +m[2]); if (!t) return null;
    const keys = Object.keys(body.fields).flatMap((k) => (k === "duration" ? ["start", "finish"] : [k]));
    op = {kind: "patch", id: t.id, before: Object.fromEntries(keys.map((k) => [k, t[k] ?? null])), after: body.fields, label: t.name};
  } else if (m[3] && body?.op) op = {kind: "move", id: +m[2], op: body.op};
  else if (method === "POST" && !m[2]) op = {kind: "create"};
  return op;
}
function undoRecord(op, data) {
  if (op?.kind === "create") { if (!data?.id) return; op.id = data.id; }
  if (op) { UNDO.push(op); if (UNDO.length > 100) UNDO.shift(); REDO.length = 0; undoButtons(); }
}
const INV = {in: "out", out: "in", up: "down", down: "up"};
async function undoStep(redo) {
  const from = redo ? REDO : UNDO, to = redo ? UNDO : REDO, op = from.pop(); undoButtons(); if (!op) return toast(redo ? "Tidak ada yang bisa di-redo" : "Tidak ada yang bisa di-undo");
  const base = `/api/timelines/${S.tl.id}/tasks`; S.undoing = true;
  try {
    const t = S.tasks.find((x) => x.id === op.id);
    if (op.kind === "patch") { if (!t) throw new Error("Tugas sudah tidak ada"); await api(`${base}/${op.id}`, {version: t.version, fields: redo ? op.after : op.before}, "PATCH"); }
    if (op.kind === "move") await api(`${base}/${op.id}/move`, {op: redo ? op.op : INV[op.op]});
    if (op.kind === "create") { if (redo) throw new Error("Tugas yang di-undo tidak bisa dibuat ulang; tambahkan lagi"); await api(`${base}/${op.id}`, undefined, "DELETE"); }
    to.push(op); await refresh(); toast(redo ? "Redo" : "Undo");
  } catch (err) { toast(err.message, true); if (err.status === 409) refresh(); }
  finally { S.undoing = false; undoButtons(); }
}
function undoButtons() { const u = $("#undo-btn"), r = $("#redo-btn"); if (u) { u.disabled = !UNDO.length; r.disabled = !REDO.length; } }

async function api(path, body, method) {
  const opt = {method: method || (body === undefined ? "GET" : "POST"), headers: {"x-milestone": "1"}};
  if (body !== undefined) { opt.headers["content-type"] = "application/json"; opt.body = JSON.stringify(body); }
  const prep = undoPrep(path, body, opt.method), r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") { show("login"); throw new Error(data.error || "Silakan login"); }
  if (!r.ok) { const e = new Error(data.error || `Gagal (${r.status})`); e.status = r.status; e.data = data; throw e; }
  undoRecord(prep, data);
  return data;
}
let toastT;
function toast(msg, bad) { const t = $("#toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 3500); }
function show(v) { document.querySelectorAll(".view").forEach((x) => { x.hidden = x.id !== "v-" + v; }); sideShow(v); for (const id of ["logout", "pw-btn", "acct-menu-btn"]) $("#" + id).hidden = v === "login"; $("#users-btn").hidden = $("#mail-btn").hidden = !S.me?.is_admin || v === "login"; $("#me-mail").hidden = $("#notif-btn").hidden = $("#help-btn").hidden = v === "login"; }
const canEdit = () => S.tl && ["owner", "editor"].includes(S.tl.role);

// ---- routing: #/ list, #/t/<id> timeline, #/users ------------------------------------------------------------------
async function route() {
  try { S.me = await api("/api/me"); } catch { return show("login"); }
  const h = location.hash;
  closeWs();
  if (h.startsWith("#/t/")) { const [id, , task] = h.slice(4).split("/"); if (task) S.openAfter = +task; return openTimeline(+id); }
  if (h === "#/users" && S.me.is_admin) return openUsers();
  if (h === "#/dashboard") return openList(true);
  if (h === "#/myday" || h === "#/mytasks") return openMy(h === "#/myday");
  if (h.startsWith("#/p/")) return openPort(+h.slice(4));
  return openList();
}

async function openList(dash) {
  show("list"); $("#crumb").textContent = dash ? "› Dashboard Ringkasan" : ""; $("#online").textContent = "";
  for (const [id, on] of [["tab-list", !dash], ["tab-dash", !!dash]]) { $("#" + id).classList.toggle("on", on); $("#" + id).setAttribute("aria-selected", on); }
  $("#dash").hidden = !dash; $("#plan-tabs").hidden = $("#plan-wrap").hidden = !!dash;
  const d = await api("/api/timelines");
  if (dash) return dashboard(d.timelines);
  S.tls = d.timelines; $("#plan-tabs").hidden = $("#plan-wrap").hidden = false; planTable(); sidePins();
}

// ---- Planner-style navigation: sidebar (My day, My tasks, My plans, Pinned) and the plans table ------------------------
// Pins and "accessed by you" are kept in this browser (localStorage), like a personal view.
const pins = () => (S.pins ??= JSON.parse(localStorage.getItem("ms-pins") || "[]"));
const recent = () => (S.recent ??= JSON.parse(localStorage.getItem("ms-recent") || "{}"));
function pinToggle(id) {
  const p = pins(), i = p.indexOf(id); if (i < 0) p.push(id); else p.splice(i, 1);
  localStorage.setItem("ms-pins", JSON.stringify(p)); sidePins(); if (!$("#v-list").hidden) planTable(); pinBtn();
}
function pinBtn() { const b = $("#pin-btn"); if (!b || !S.tl) return; const on = pins().includes(S.tl.id); b.classList.toggle("on", on); b.title = tr(on ? "Lepas sematan" : "Sematkan"); b.setAttribute("aria-pressed", on); }
function ago(ms) {
  if (!ms) return "–"; const m = Math.round((Date.now() - ms) / 60000);
  return m < 1 ? tr("baru saja") : m < 60 ? `${m} ${tr("mnt lalu")}` : m < 1440 ? `${Math.round(m / 60)} ${tr("jam lalu")}` : tgl(new Date(ms).toISOString().slice(0, 10));
}
async function planTable() {
  const f = S.planFilter || "recent", q = ($("#plan-q").value || "").trim().toLowerCase(), rc = recent();
  document.querySelectorAll("#plan-tabs [data-pf]").forEach((b) => { b.classList.toggle("on", b.dataset.pf === f); b.setAttribute("aria-selected", b.dataset.pf === f); });
  let mine = null;
  if (f === "recommended") { try { mine = new Set((await api("/api/mytasks")).tasks.map((t) => t.timeline_id)); } catch { mine = new Set(); } }
  let ts = (S.tls || []).filter((t) => !q || t.name.toLowerCase().includes(q));
  ts = ts.filter((t) => ({shared: t.members > 1, personal: t.members <= 1, pinned: pins().includes(t.id), recommended: mine?.has(t.id) && !pins().includes(t.id)}[f] ?? true));
  if (f === "recent") ts.sort((a, b) => (rc[b.id] || 0) - (rc[a.id] || 0) || a.name.localeCompare(b.name));
  const note = f === "recommended" ? `<caption class="muted small">${tr("Timeline yang punya tugas belum selesai dengan nama Anda di kolom PIC, dan belum disematkan.")}</caption>` : "";
  $("#plan-table").innerHTML = note + `<thead><tr><th>${tr("Nama")}</th><th></th><th>${tr("Progres")}</th><th>${tr("Diakses oleh Anda")}</th><th>${tr("Privasi")}</th><th>${tr("Dibagikan dengan")}</th></tr></thead><tbody>`
    + (ts.map((t) => { const s = t.summary, on = pins().includes(t.id), sh = t.members > 1;
      return `<tr><td><a href="#/t/${t.id}" class="pname"><span class="pav" aria-hidden="true">${esc(planInit(t.name))}</span>${esc(t.name)}</a><div class="muted small">${s.tasks} ${tr("tugas")} · ${s.done} ${tr("selesai")} · ${s.late} ${tr("terlambat")}</div></td>
        <td><button type="button" class="link pinb${on ? " on" : ""}" data-pin="${t.id}" title="${tr(on ? "Lepas sematan" : "Sematkan")}" aria-label="${tr(on ? "Lepas sematan" : "Sematkan")} ${esc(t.name)}" aria-pressed="${on}">📌</button></td>
        <td>${pc(s.pct)}</td><td>${ago(rc[t.id])}</td><td>${sh ? `👥 ${tr("Dibagikan")}` : `🔒 ${tr("Hanya Anda")}`}</td><td class="small">${sh ? esc((t.member_names || []).join(", ")) : ""}</td></tr>`; }).join("")
    || `<tr><td colspan="6" class="muted">${tr("Tidak ada timeline di sini.")}</td></tr>`) + "</tbody>";
}
const planInit = (n) => String(n).split(/[\s_\-&]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
function sideShow(v) {
  const side = $("#side"); side.hidden = v === "login"; if (v !== "login" && !S.ports) { S.ports = []; sidePorts(); }
  side.classList.toggle("mini", localStorage.getItem("ms-side") === "mini"); $("#side-tog").setAttribute("aria-expanded", !side.classList.contains("mini"));
  const nav = v === "my" ? (S.myDay ? "myday" : "mytasks") : v === "list" ? "plans" : "";
  document.querySelectorAll("#side [data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === nav));
}
async function sidePorts() {
  try { S.ports = await api("/api/portfolios"); } catch { return; }
  $("#side-ports").innerHTML = S.ports.map((p) => `<a href="#/p/${p.id}" class="${location.hash === "#/p/" + p.id ? "on" : ""}" title="${esc(p.name)}"><span class="pav" aria-hidden="true">${esc(planInit(p.name))}</span><span class="lbl">${esc(p.name)}</span></a>`).join("")
    || `<p class="muted small lbl">${tr("Kelompokkan beberapa timeline dengan ＋.")}</p>`;
}
// Portfolio page (Planner portfolios): one row per timeline with progress, dates, late tasks and goals
async function openPort(id) {
  let d; try { d = await api(`/api/portfolios/${id}`); } catch (err) { toast(err.message, true); location.hash = "#/"; return; }
  S.port = d; show("port"); $("#crumb").textContent = "› " + d.name; $("#online").textContent = ""; $("#port-title").textContent = d.name; sidePorts();
  $("#port-table").innerHTML = `<thead><tr><th>${tr("Timeline")}</th><th>Lead</th><th>${tr("Progres")}</th><th>Start</th><th>Finish</th><th>${tr("Tugas")}</th><th>${tr("Terlambat")}</th><th>Goals</th></tr></thead><tbody>`
    + (d.rows.map((r) => `<tr><td><a href="#/t/${r.id}">${esc(r.name)}</a></td><td>${esc(r.lead || "")}</td><td><div class="gbar"><i data-wpct="${r.summary.pct || 0}"></i></div> ${pc(r.summary.pct)}</td><td>${tglS(r.start)}</td><td>${tglS(r.finish)}</td><td class="n">${r.summary.tasks}</td><td class="n${r.summary.late ? " st-late" : ""}">${r.summary.late || 0}</td>`
      + `<td>${r.goals.map((g) => `<span class="chip st-${GOAL_CLS[g.status] || "planned"}" title="${esc(g.status || "")}">${esc(g.name)}</span>`).join(" ")}</td></tr>`).join("")
      || `<tr><td colspan="8" class="muted">${tr("Belum ada timeline di portofolio ini. Klik Ubah untuk menambahkan.")}</td></tr>`) + "</tbody>";
  paint($("#port-table"));
}
async function portDlg(p) {
  S.portEdit = p?.id ?? null; const tls = (await api("/api/timelines")).timelines;
  $("#po-name").value = p?.name || ""; $("#po-msg").textContent = "";
  $("#po-tls").innerHTML = tls.map((t) => `<label class="inline"><input type="checkbox" value="${t.id}"${p?.timelines.includes(t.id) ? " checked" : ""}> ${esc(t.name)}</label>`).join("") || `<p class="muted small">${tr("Belum ada timeline.")}</p>`;
  $("#d-port").showModal(); $("#po-name").focus();
}
$("#port-new").addEventListener("click", () => portDlg(null));
$("#port-edit").addEventListener("click", () => portDlg(S.ports.find((p) => p.id === S.port.id) || {...S.port, timelines: S.port.rows.map((r) => r.id)}));
$("#port-del").addEventListener("click", async () => { if (!confirm(tr("Hapus portofolio ini? Timeline di dalamnya tidak ikut terhapus."))) return; await api(`/api/portfolios/${S.port.id}`, undefined, "DELETE"); location.hash = "#/"; sidePorts(); });
$("#po-x").addEventListener("click", () => $("#d-port").close());
$("#po-form").addEventListener("submit", async (e) => {
  e.preventDefault(); const b = {name: $("#po-name").value, timelines: [...document.querySelectorAll("#po-tls input:checked")].map((x) => +x.value)};
  try { const r = await api(`/api/portfolios${S.portEdit ? "/" + S.portEdit : ""}`, b, S.portEdit ? "PATCH" : "POST"); $("#d-port").close(); await sidePorts(); location.hash = `#/p/${S.portEdit || r.id}`; if (S.portEdit) openPort(S.portEdit); } catch (err) { $("#po-msg").textContent = err.message; }
});
async function sidePins() {
  if (!S.tls) { try { S.tls = (await api("/api/timelines")).timelines; } catch { return; } }
  const by = new Map(S.tls.map((t) => [t.id, t]));
  $("#side-pins").innerHTML = pins().filter((id) => by.has(id)).map((id) => { const t = by.get(id);
    return `<a href="#/t/${id}" class="${S.tl?.id === id && !$("#v-tl").hidden ? "on" : ""}" title="${esc(t.name)}"><span class="pav" aria-hidden="true">${esc(planInit(t.name))}</span><span class="lbl">${esc(t.name)}</span></a>`; }).join("")
    || `<p class="muted small lbl">${tr("Sematkan timeline dengan 📌 di daftar Timeline saya.")}</p>`;
}
async function openMy(day) {
  S.myDay = day; show("my"); $("#crumb").textContent = ""; $("#online").textContent = "";
  $("#my-title").textContent = tr(day ? "Hari saya" : "Tugas saya");
  const d = await api("/api/mytasks"), open = d.tasks.filter((t) => t.state !== "done"), q = ($("#my-q").value || "").trim().toLowerCase();
  const cat = $("#my-cat").value, inCat = (t) => (cat === "all" ? true : cat === "private" ? t.private : t.assigned && !t.private);
  const list = (day ? open.filter((t) => t.myday || (t.assigned && ((t.finish && t.finish <= d.today) || (t.start && t.start <= d.today)))) : d.tasks.filter(inCat))
    .filter((t) => !q || `${t.name} ${t.timeline}`.toLowerCase().includes(q));
  $("#my-cat").closest("label").hidden = day; $("#my-addf").hidden = !day && cat === "assigned";
  const board = V.myboard === "board"; $("#my-vlist").setAttribute("aria-pressed", String(!board)); $("#my-vboard").setAttribute("aria-pressed", String(board));
  $("#my-listwrap").hidden = board; $("#my-board").hidden = !board;
  const h = new Date().getHours();  // Planner My day greeting
  $("#my-greet").textContent = day ? `${tr(h < 11 ? "Selamat pagi" : h < 15 ? "Selamat siang" : h < 19 ? "Selamat sore" : "Selamat malam")}, ${S.me.name || S.me.username}` : "";
  $("#my-note").textContent = tr(day ? "Tugas yang ditugaskan ke Anda yang sedang berjalan, jatuh tempo hari ini atau terlambat." : $("#my-cat").value === "private" ? "Tugas pribadi: tugas Anda di luar timeline bersama. Hanya terlihat oleh Anda." : $("#my-cat").value === "all" ? "Semua tugas Anda: yang ditugaskan dan tugas pribadi." : "Ditugaskan ke saya: tugas dengan nama Anda (username, nama atau email) di kolom PIC, dari semua timeline yang bisa Anda buka. Tugas selesai dicoret di bawah.");
  const row = (t) => `<tr class="${t.state === "done" ? "mydone" : ""}"><td><span class="ck" aria-hidden="true">${t.state === "done" ? "✔" : "○"}</span> <a href="#/t/${t.timeline_id}" data-task="${t.id}">${esc(t.name)}</a> <button type="button" class="link sun${t.myday ? " on" : ""}" data-myday="${t.id}" data-on="${t.myday ? 1 : ""}" aria-pressed="${!!t.myday}" title="${esc(tr(t.myday ? "Hapus dari Hari saya" : "Tambahkan ke Hari saya"))}" aria-label="${esc(tr(t.myday ? "Hapus dari Hari saya" : "Tambahkan ke Hari saya"))}">☀</button></td><td><span class="pav" aria-hidden="true">${esc(planInit(t.timeline))}</span> ${esc(t.timeline)}</td><td>${tglS(t.start)}</td><td>${tglS(t.finish)}</td><td>${pc(t.pct)}</td><td>${esc(t.priority)}</td><td class="st-${t.state}">${STATE[t.state]}</td></tr>`;
  const empty = `<tr><td colspan="7" class="muted">${tr("Tidak ada tugas yang ditugaskan ke Anda.")} ${esc(tr("Isi kolom PIC dengan username atau nama akun Anda:"))} <b>${esc(S.me.username)}</b>${S.me.name ? ` / <b>${esc(S.me.name)}</b>` : ""}.</td></tr>`;
  $("#my-table").innerHTML = `<thead><tr><th>${tr("Nama tugas")}</th><th>${tr("Sumber")}</th><th>Start</th><th>Finish</th><th>%</th><th>${tr("Prioritas")}</th><th>${tr("Status")}</th></tr></thead><tbody>`
    + (list.map(row).join("") || empty) + "</tbody>";
  if (board) {  // Planner My day / My tasks > Board: columns by progress
    const cols = [["planned", "Belum dimulai"], ["progress", "Sedang berjalan"], ["late", "Terlambat"], ["done", "Selesai"]];
    $("#my-board").innerHTML = cols.map(([k, l]) => { const its = list.filter((t) => t.state === k);
      return `<section class="bcol"><h3>${tr(l)} <span class="muted small">${its.length}</span></h3><div class="bcol-scroll">${its.map((t) => `<a class="bcard" href="#/t/${t.timeline_id}" data-task="${t.id}"><div class="bc-title">${esc(t.name)}</div><div class="small muted"><span class="pav" aria-hidden="true">${esc(planInit(t.timeline))}</span> ${esc(t.timeline)}${t.finish ? " · " + tglS(t.finish) : ""}</div></a>`).join("") || `<p class="muted small">${tr("Kosong")}</p>`}</div></section>`; }).join("");
  }
}
$("#my-cat").addEventListener("change", () => openMy(S.myDay));
for (const [id, v] of [["#my-vlist", "list"], ["#my-vboard", "board"]]) $(id).addEventListener("click", () => { V.myboard = v; localStorage.setItem("ms-view", JSON.stringify(V)); openMy(S.myDay); });
$("#my-addf").addEventListener("submit", async (e) => { e.preventDefault(); const name = $("#my-add").value.trim(); if (!name) return;
  try { const r = await api("/api/private", {name}); if (S.myDay) await api(`/api/myday/${r.id}`, undefined, "POST"); $("#my-add").value = ""; await openMy(S.myDay); toast(tr("Tugas pribadi ditambahkan")); } catch (err) { toast(err.message, true); } });
$("#my-board").addEventListener("click", (e) => { const a = e.target.closest("a[data-task]"); if (a) S.openAfter = +a.dataset.task; });

$("#my-q").addEventListener("input", () => openMy(S.myDay));
$("#my-table").addEventListener("click", async (e) => { const b = e.target.closest("[data-myday]"); if (!b) return; e.preventDefault();
  try { await api(`/api/myday/${b.dataset.myday}`, undefined, b.dataset.on ? "DELETE" : "POST"); await openMy(S.myDay); } catch (err) { toast(err.message, true); } });

// ---- Dashboard Ringkasan (Gantt Studio): status donut, cost per project, cross-project table ---------------------------
const ST_COL = [["planned", "Planned", "s_planned"], ["progress", "InProgress", "s_progress"], ["done", "Completed", "s_done"], ["late", "Overdue", "s_late"]].map(([k, l, c]) => [k, l, c]);
const col = (k) => V.colors[k] || STUDIO[k];
// the Content-Security-Policy blocks inline style attributes, so sizes and colours are set from data attributes
function paint(root) {
  root.querySelectorAll("[data-h]").forEach((e) => { e.style.height = e.dataset.h + "%"; });
  root.querySelectorAll("[data-bg]").forEach((e) => { e.style.background = e.dataset.bg; });
  root.querySelectorAll("[data-wpx]").forEach((e) => { e.style.width = e.dataset.wpx + "px"; });
  root.querySelectorAll("[data-wpct]").forEach((e) => { e.style.width = Math.min(100, +e.dataset.wpct) + "%"; });
  root.querySelectorAll("[data-hue]").forEach((e) => { e.style.setProperty("--h", e.dataset.hue); });
  root.querySelectorAll(".cbar").forEach((e) => { const c = +e.dataset.col, n = +e.dataset.span; e.style.left = `calc(${c} * 100% / 7 + 3px)`; e.style.width = `calc(${n} * 100% / 7 - 6px)`; e.style.top = `${26 + 23 * +e.dataset.lane}px`; });
  root.querySelectorAll(".cw").forEach((e) => { e.querySelector(".cw-days").style.minHeight = `${Math.max(110, 52 + 23 * +e.dataset.lanes)}px`; });
}
function dashboard(tls) {
  const tot = {planned: 0, progress: 0, done: 0, late: 0}; tls.forEach((t) => { for (const k in tot) tot[k] += t.summary[k] || 0; });
  const sum = Object.values(tot).reduce((a, b) => a + b, 0), r = 68, C = 2 * Math.PI * r; let off = 0;
  const arcs = sum ? ST_COL.map(([k, , c]) => { const len = tot[k] / sum * C, a = `<circle cx="95" cy="95" r="${r}" fill="none" stroke="${col(c)}" stroke-width="24" stroke-dasharray="${len.toFixed(2)} ${C.toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}" transform="rotate(-90 95 95)"/>`; off += len; return a; }).join("") : `<circle cx="95" cy="95" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="24"/>`;
  $("#dash-donut").innerHTML = `<div class="donut"><svg viewBox="0 0 190 190" width="190" height="190" role="img" aria-label="Distribusi status tugas">${arcs}<text x="95" y="95" text-anchor="middle" class="dn">${sum}</text><text x="95" y="114" text-anchor="middle" class="dl">Total Tugas</text></svg>`
    + `<div class="dleg">${ST_COL.map(([k, l, c]) => `<div><i data-bg="${col(c)}"></i>${l} <b>${tot[k]} (${sum ? Math.round(tot[k] / sum * 100) : 0}%)</b></div>`).join("")}</div></div>`;
  const max = Math.max(1, ...tls.flatMap((t) => [t.summary.ecost, t.summary.acost])), any = tls.some((t) => t.summary.ecost || t.summary.acost);
  $("#dash-bars").innerHTML = `<div class="bars">${tls.map((t) => `<div class="bp"><div class="bpair"><span class="be" data-h="${t.summary.ecost / max * 100}" title="Estimasi ${esc(t.name)}: ${money(t.summary.ecost, t.currency)}"></span><span class="ba" data-h="${t.summary.acost / max * 100}" title="Aktual ${esc(t.name)}: ${money(t.summary.acost, t.currency)}"></span></div><div class="bl" title="${esc(t.name)}">${esc(t.name)}</div></div>`).join("")}</div>`
    + `<p class="dleg h"><span><i class="be"></i>Estimasi</span><span><i class="ba"></i>Aktual</span></p>` + (any ? "" : `<p class="muted small c">Belum ada data biaya yang diisi — isi Estimasi/Aktual biaya atau tarif resource untuk melihat perbandingan.</p>`);
  paint($("#dash"));
  $("#dash-table").innerHTML = "<tr><th>Proyek</th><th>Lead</th><th>Total Tugas</th><th>Selesai</th><th>Belum</th><th>Berjalan</th><th>Belum mulai</th><th>Terlambat</th><th>% Progres</th><th>Mulai</th><th>Selesai</th><th>Sisa waktu</th><th>Prioritas</th><th>Anggaran</th><th>Biaya baseline</th><th>Est. Biaya</th><th>Aktual Biaya</th><th>% Over Budget</th></tr>"
    + tls.map((t) => { const s = t.summary, ref = s.budget || s.ecost, over = ref ? (s.acost - ref) / ref * 100 : null, sisa = s.finish ? Math.round((ms(s.finish) - ms(new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10))) / 864e5) : null;
      return `<tr><td><a href="#/t/${t.id}">${esc(t.name)}</a></td><td>${esc(s.lead || "–")}</td><td class="n">${s.tasks}</td><td class="n good">${s.done}</td><td class="n">${s.tasks - s.done}</td><td class="n">${s.progress}</td><td class="n">${s.planned}</td><td class="n${s.late ? " bad" : ""}">${s.late}</td><td class="n b">${s.pct == null ? "–" : Math.round(s.pct) + "%"}</td><td>${tglS(s.start)}</td><td>${tglS(s.finish)}</td><td class="n${sisa != null && sisa < 0 ? " bad" : ""}">${sisa == null ? "–" : sisa >= 0 ? sisa + " hari" : "lewat " + -sisa + " hari"}</td>`
        + `<td>${esc(["CRITICAL", "HIGH", "NORMAL", "LOW"].filter((p) => (s.priority || {})[p]).map((p) => `${s.priority[p]} ${p.toLowerCase()}`).join(" · ") || "–")}</td>`
        + `<td class="n">${s.budget == null ? "–" : money(s.budget, t.currency)}</td><td class="n">${money(s.bcost, t.currency)}</td><td class="n">${money(s.ecost, t.currency)}</td><td class="n">${money(s.acost, t.currency)}</td><td class="n${over > 0 ? " bad" : ""}">${over == null ? "–" : Math.round(over) + "%"}</td></tr>`; }).join("");
}

// ---- timeline -----------------------------------------------------------------------------------------------------
async function openTimeline(id) {
  const d = await api(`/api/timelines/${id}`);
  S.tl = d; S.tasks = d.tasks; S.rev = d.rev; S.peers.clear(); S.fold.clear(); $("#v-tl").dataset.theme = d.theme || "";
  S.goals = []; show("tl"); render(); toToday(); openWs(id); loadGoals();
  if (S.openAfter) { const t = S.openAfter; S.openAfter = null; if (S.tasks.some((x) => x.id === t)) { selectTask(t); openTask(t); } }
  recent()[id] = Date.now(); localStorage.setItem("ms-recent", JSON.stringify(S.recent)); pinBtn(); sidePins();
}

function applyChanges(d) {
  const byId = new Map(S.tasks.map((t) => [t.id, t]));
  for (const t of d.tasks) { if (t.deleted) byId.delete(t.id); else byId.set(t.id, t); }
  S.tasks = [...byId.values()].sort((a, b) => a.pos - b.pos || a.id - b.id);
  Object.assign(S.tl, d.timeline, {role: S.tl.role, members: S.tl.members});
  S.rev = d.rev;
}

async function refresh() {
  if (!S.tl) return;
  const d = await api(`/api/timelines/${S.tl.id}/changes?since=${S.rev}`);
  if (d.rev === S.rev) return;
  applyChanges(d); render();
}

function openWs(id) {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/${id}`);
  S.ws = ws;
  ws.onopen = () => { $("#live").className = "live on"; $("#live").title = "Real-time tersambung"; sendFocus(); refresh(); };
  ws.onclose = () => { $("#live").className = "live"; $("#live").title = "Real-time terputus, menyambung ulang…"; if (S.ws === ws) setTimeout(() => { if (S.ws === ws && S.tl) openWs(id); }, 3000); };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "rev" && m.rev > S.rev) {
      if (m.tasks && m.prev === S.rev) { applyChanges({rev: m.rev, tasks: m.tasks, timeline: {}}); render(); }  // the change came with the message
      else refresh().catch(() => {});
    }
    else if (m.type === "presence") { if (m.gone) S.peers.delete(m.cid); else S.peers.set(m.cid, m); peers(); }
    else if (m.type === "members") api(`/api/timelines/${id}`).then((d) => { S.tl.members = d.members; S.tl.role = d.role; render(); }).catch(() => {});
    else if (m.type === "goals") loadGoals();
    else if (m.type === "files") { if ($("#d-task").open && S.edit?.id === m.task) fileList().catch(() => {}); }
    else if (m.type === "comment") { if ($("#d-task").open && S.edit?.id === m.task && !document.querySelector('#d-task [data-tp="chat"]').hidden) chatLoad().catch(() => {}); }
    else if (m.type === "archived") { toast("Timeline ini diarsipkan"); location.hash = "#/"; }
  };
}
function closeWs() { const w = S.ws; S.ws = null; S.tl = null; if (w) w.close(); }
function sendFocus() { if (S.ws?.readyState === 1) S.ws.send(JSON.stringify({focus: S.focus})); }
setInterval(sendFocus, 20000);  // heartbeat; peers older than 50 s are dropped
setInterval(peers, 10000);

function peers() {
  const now = Date.now() / 1000, mine = S.me?.name || S.me?.username;
  for (const [k, p] of S.peers) if (now - p.at > 50) S.peers.delete(k);
  const names = [...new Set([...S.peers.values()].map((p) => p.user))];
  $("#online").innerHTML = names.length ? `${names.length} sedang membuka: ` + names.map((n) => `<span class="av" title="${esc(n)}">${esc(n.slice(0, 2).toUpperCase())}</span>`).join("") : "";
  document.querySelectorAll("[data-busy]").forEach((el) => el.removeAttribute("data-busy"));
  for (const p of S.peers.values()) if (p.focus && p.user !== mine) document.querySelectorAll(`.row-${p.focus}`).forEach((el) => { el.dataset.busy = p.user; el.title = `Sedang dibuka oleh ${p.user}`; });
}
const busyBy = (id) => [...S.peers.values()].find((p) => p.focus === id && p.user !== (S.me?.name || S.me?.username))?.user;

function stateOf(t) {
  const today = S.tl.today;
  if ((t.pct || 0) >= 100 || t.status === "Completed") return "done";
  if (t.finish && t.finish < today) return "late";
  if ((t.pct || 0) > 0 || (t.start && t.start <= today)) return "progress";
  return "planned";
}

// critical path (MS Project: Critical / Total Slack), fetched from the server whenever the timeline revision changes
const RDAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"];  // resource calendar: Monday = 0 (as on the server)
const SD = () => S.tl.status_date || S.tl.today;  // MS Project Status Date (empty = today)
// warnings like MS Project's indicators: missed deadline, SNLT / FNLT constraint not met
function warnOf(t) {
  const w = []; if (t.grp) return w;
  if (t.deadline && t.finish && t.finish > t.deadline) w.push(`Finish ${tgl(t.finish)} melewati deadline ${tgl(t.deadline)}`);
  if (t.cons === "SNLT" && t.cdate && t.start > t.cdate) w.push(`Start No Later Than ${tgl(t.cdate)} tidak terpenuhi`);
  if (t.cons === "FNLT" && t.cdate && t.finish > t.cdate) w.push(`Finish No Later Than ${tgl(t.cdate)} tidak terpenuhi`);
  const ov = (S.over || {})[t.id]; if (ov) w.push(`${tr("Resource kelebihan beban")}: ${ov.join(", ")}`);
  if (t.custom?._lvl) w.push(`${tr("Leveling delay")} ${t.custom._lvl.split("|")[1]} ${tr("hari kerja")}`);
  return w;
}
const critOf = (t) => !!(S.crit || {})[t.id]?.critical, slackOf = (t) => (S.crit || {})[t.id]?.slack;
async function loadCrit() { const rev = S.tl.rev; try { [S.crit, S.over] = await Promise.all([api(`/api/timelines/${S.tl.id}/critical`), api(`/api/timelines/${S.tl.id}/overallocated`)]); S.critRev = rev; render(); } catch { /* shown without it */ } }
const wdiff = (a, b) => (a && b ? Math.round((ms(a) - ms(b)) / 864e5) : null), vtxt = (v) => (v == null ? "" : (v > 0 ? "+" : "") + v + " hr");
// Sort (MS Project: View > Sort, "keep outline structure") and Group by (View > Group by); view only, saved per browser
const PRANK = {CRITICAL: 0, HIGH: 1, NORMAL: 2, LOW: 3};
const SORTKEY = {name: (t) => t.name.toLowerCase(), start: (t) => t.start || "9999", finish: (t) => t.finish || "9999", dur: (t) => t.duration ?? 1e9,
  pct: (t) => t.pct ?? -1, priority: (t) => PRANK[t.priority] ?? 9, resource: (t) => (t.resource || "~").toLowerCase(), deadline: (t) => t.deadline || "9999",
  slack: (t) => slackOf(t) ?? 1e9, astart: (t) => t.astart || "9999", afinish: (t) => t.afinish || "9999"};
const GROUPS = {priority: ["Prioritas", (t) => t.priority || "(tanpa prioritas)"], resource: ["PIC / resource", (t) => (t.resource || "").split(/[,;]/)[0].trim() || "(tanpa PIC)"],
  status: ["Status", (t) => STATE[stateOf(t)]], crit: ["Kritis", (t) => (critOf(t) ? "Tugas kritis" : "Tidak kritis")]};
function arrange(list) {
  const sk = SORTKEY[V.sort?.key], dir = V.sort?.dir === "desc" ? -1 : 1, cmp = (a, b) => { const x = sk(a), y = sk(b); return (x < y ? -1 : x > y ? 1 : 0) * dir; };
  if (V.group && GROUPS[V.group]) {
    const [, gf] = GROUPS[V.group], m = new Map();
    list.filter((t) => !t.parent).forEach((t) => { const k = gf(t); if (!m.has(k)) m.set(k, []); m.get(k).push(t); });
    let n = 0; return [...m.entries()].sort((a, b) => (V.group === "priority" ? (PRANK[a[0]] ?? 9) - (PRANK[b[0]] ?? 9) : String(a[0]).localeCompare(String(b[0]))))
      .flatMap(([k, ts]) => [{id: -(++n), grp: true, name: `${k} (${ts.length})`, level: 0, wbs: ""}, ...(sk ? [...ts].sort(cmp) : ts)]);
  }
  if (!sk) return list;
  const out = [], walk = (items) => {  // items: [{t, kids}] sorted among siblings, outline kept
    items.sort((a, b) => cmp(a.t, b.t)).forEach((n) => { out.push(n.t); walk(n.kids); });
  };
  const root = [], stack = [];
  list.forEach((t) => { const n = {t, kids: []}; while (stack.length && stack[stack.length - 1].t.level >= t.level) stack.pop(); (stack.length ? stack[stack.length - 1].kids : root).push(n); stack.push(n); });
  walk(root); return out;
}
// selected row (MS Project: the active task) for keyboard shortcuts
function selectTask(id) {
  S.sel = id; document.querySelectorAll("#gantt tr.sel").forEach((r) => r.classList.remove("sel"));
  document.querySelectorAll(`#gantt tr.row-${id}`).forEach((r) => r.classList.add("sel"));
}
// Planner "Due date" filter buckets (Late, Today, Tomorrow, This week, Next week, Upcoming, No date)
function dueOf(t, k = "finish") {
  if (!t[k]) return "none";
  const today = S.tl.today, d = (ms(t[k]) - ms(today)) / DAY, wd = (new Date(today + "T00:00:00").getDay() + 6) % 7;
  if (stateOf(t) !== "done" && d < 0) return "late";
  if (d === 0) return "today"; if (d === 1) return "tomorrow";
  if (d > 0 && d <= 6 - wd) return "week"; if (d > 6 - wd && d <= 13 - wd) return "next";
  return d > 0 ? "later" : "past";
}
function visible() {
  const f = $("#state").value, q = $("#q").value.trim().toLowerCase(), pr = $("#prio").value, rs = $("#res").value.toLowerCase(), ts = S.tasks;
  const hasRes = (t) => (t.resource || "").split(/[,;]/).some((x) => x.trim().toLowerCase() === rs);
  const lb = $("#flabel").value, bk = +$("#fbucket").value || 0, du = $("#fdue").value, sd = $("#fstart").value, gl = +$("#fgoal").value || 0;
  const gt = gl ? new Set((S.goals || []).find((g) => g.id === gl)?.tasks || []) : null;
  const hit = (t) => !t.parent && (!gt || gt.has(t.id)) && (!sd || dueOf(t, "start") === sd) && (!lb || labels(t).includes(lb)) && (!bk || bucketOf(t)?.id === bk) && (!du || dueOf(t) === du) && (!f || (f === "crit" ? critOf(t) : f === "warn" ? warnOf(t).length : stateOf(t) === f)) && (!pr || t.priority === pr) && (!rs || hasRes(t))
    && (!q || `${t.wbs} ${t.name} ${t.resource} ${t.notes} ${Object.values(t.custom || {}).join(" ")}`.toLowerCase().includes(q));
  const any = f || q || pr || rs || lb || bk || du || sd || gl;
  const keep = ts.map(() => false);
  ts.forEach((t, i) => { if (!any || hit(t)) { keep[i] = true; for (let j = i - 1, lv = t.level; j >= 0 && lv > 0; j--) if (ts[j].level < lv) { keep[j] = true; lv = ts[j].level; } } });
  const out = []; let hide = -1;
  ts.forEach((t, i) => { if (hide >= 0 && t.level > hide) return; hide = -1; if (!keep[i]) return; out.push(t); if (t.parent && S.fold.has(t.id)) hide = t.level; });
  const n = [f, pr, rs, lb, bk, du, sd, gl].filter(Boolean).length;  // Planner: Filter (n) and "x results"
  $("#fn").textContent = n ? `(${n})` : ""; $("#fbtn").classList.toggle("on", !!n);
  $("#fcount").textContent = any ? `${ts.filter(hit).length} ${tr("hasil")}` : "";
  return out;
}

function kpis() {
  const leaves = S.tasks.filter((t) => !t.parent && !t.custom?._inactive), c = {done: 0, late: 0, progress: 0, planned: 0};
  leaves.forEach((t) => { c[stateOf(t)]++; });
  const live = S.tasks.filter((t) => !t.custom?._inactive), tops = live.filter((t) => !t.level && t.start), dd = (t) => (ms(t.finish) - ms(t.start)) / DAY + 1;
  const w = tops.reduce((a, t) => a + dd(t), 0), pct = w ? tops.reduce((a, t) => a + dd(t) * (t.pct || 0), 0) / w : null;
  const fin = live.reduce((a, t) => t.finish && t.finish > a ? t.finish : a, ""), left = fin ? Math.round((ms(fin) - ms(S.tl.today)) / DAY) : null;
  const sum = (k) => leaves.reduce((a, t) => a + (+t[k] || 0), 0), est = leaves.reduce((a, t) => a + estCost(t), 0), act = sum("acost"), bud = S.tl.budget;
  const pr = {}; leaves.forEach((t) => { if (t.priority) pr[t.priority] = (pr[t.priority] || 0) + 1; });
  const KEY = {"Total tugas": "tasks", "Selesai": "done", "Progres proyek": "pct", "Sisa waktu": "left", "Estimasi biaya": "ecost", "Aktual biaya": "acost", "Anggaran": "budget", "Prioritas": "prio"};
  const k = (lbl, val, sub, cls = "") => !(V.kpis || []).includes(KEY[lbl]) ? "" : `<div class="kpi"><div class="lbl">${lbl}</div><div class="val ${cls}">${val}</div><div class="muted small">${sub}</div></div>`;
  $("#kpis").innerHTML = k("Total tugas", leaves.length, `${c.progress} berjalan · ${c.planned} belum mulai`) + k("Selesai", c.done, `${c.late} terlambat`, "good")
    + k("Progres proyek", pc(pct), "berbobot durasi", "pct") + k("Sisa waktu", left == null ? "–" : left >= 0 ? `${left} hari` : `lewat ${-left} hari`, fin ? `selesai ${tgl(fin)}` : "", left != null && left < 0 ? "bad" : "warn")
    + (!costOn() ? "" : k("Estimasi biaya", money(est), `baseline ${money(sum("bcost"))}`) + k("Aktual biaya", money(act), est ? `${Math.round(act / est * 100)}% dari estimasi` : "", act > est && est ? "bad" : "")
    + (bud != null ? k("Anggaran", money(bud), `sisa ${money(bud - act)} · ${bud ? (act > bud ? "over " + Math.round((act - bud) / bud * 100) + "%" : Math.round(act / bud * 100) + "% terpakai") : ""}`, act > bud ? "bad" : "good") : ""))
    + (Object.keys(pr).length ? k("Prioritas", ["CRITICAL", "HIGH", "NORMAL", "LOW"].filter((p) => pr[p]).map((p) => `${pr[p]} ${p.toLowerCase()}`).join(" · "), "tugas per prioritas", "sm") : "");
  $("#kpis").hidden = !$("#kpis").innerHTML;
}

// ---- Gantt grid: frozen task columns and date header ---------------------------------------------------------------
// column width per scale in px per column (Tampilan > Lebar kolom); default week = 41 px like the Gantt Studio sample
const COLDAYS = {hour: 1 / 24, day: 1, week: 7, month: 30.44, quarter: 91.3, year: 365.25}, COLW = {hour: 10, day: 22, week: 41, month: 61, quarter: 68, year: 110};
const SCALE = new Proxy({}, {get: (_, k) => (+(V.colw || {})[k] || COLW[k]) / COLDAYS[k]});
const wkStart = (d) => d.getUTCDay() === +V.ws;
const wkNo = (d) => V.wn === "iso" ? isoWeek(d) : Math.ceil(d.getUTCDate() / 7);
const Qr = (d) => Math.floor(d.getUTCMonth() / 3) + 1;
function header(lo, hi, x, scale, W) {
  let g = `<rect width="${W}" height="${HEAD}" class="hbg"/>`; const now = new Date(ms(S.tl.today));
  for (let t = lo; t < hi; t += DAY) {
    const d = new Date(t), iso = d.toISOString().slice(0, 10), xx = x(iso), dd = d.getUTCDate(), m = d.getUTCMonth(), y = d.getUTCFullYear();
    if (scale === "hour") {
      const hari = ["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"][d.getUTCDay()];
      g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 4}" y="14" class="h b${iso === S.tl.today ? " now" : ""}">${hari} ${dd} ${BLN[m].slice(0, 3)} ${String(y).slice(2)}</text>`;
      for (let h = 0; h < 24; h += 3) g += `<text x="${xx + h * 10 + 2}" y="33" class="h">${String(h).padStart(2, "0")}</text>`;
    } else if (scale === "day" || scale === "week") {
      if (dd === 1 || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 3}" y="14" class="h b">${BLN[m].slice(0, 3)}-${String(y).slice(2)}</text>`;
      if (scale === "day") g += `<text x="${xx + 11}" y="33" class="h c${iso === S.tl.today ? " now" : ""}">${dd}</text>`;
      else if (wkStart(d)) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 24.5}" y="33" class="h c${now >= d && now < new Date(t + 7 * DAY) ? " now" : ""}">W${wkNo(d)}</text>`;
    } else if (scale === "month" || scale === "quarter") {
      if ((m === 0 && dd === 1) || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 3}" y="14" class="h b">${y}</text>`;
      if (scale === "month" && dd === 1) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 30}" y="33" class="h c${now.getUTCMonth() === m && now.getUTCFullYear() === y ? " now" : ""}">${BLN[m].slice(0, 3)}</text>`;
      if (scale === "quarter" && dd === 1 && m % 3 === 0) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 34}" y="33" class="h c${Qr(now) === Qr(d) && now.getUTCFullYear() === y ? " now" : ""}">Q${Qr(d)}</text>`;
    } else if ((m === 0 && dd === 1) || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 55}" y="26" class="h c b${now.getUTCFullYear() === y ? " now" : ""}">${y}</text>`;
  }
  return g;
}

function body(tasks, lo, hi, x, scale, W) {
  const label = V.label, R = ROWH(), sp = split(), H = tasks.length * R, ppd = SCALE[scale], cal = S.tl.calendar || {days: [0, 1, 2, 3, 4], holidays: []}, hol = new Set(cal.holidays || []); let g = "";
  tasks.forEach((t, i) => { if (t.parent || t.grp) g += `<rect y="${i * R}" width="${W}" height="${R}" class="${t.grp ? "grpbg" : "parbg"}"/>`; g += `<line x1="0" y1="${(i + 1) * R}" x2="${W}" y2="${(i + 1) * R}" class="gl"/>`; });
  for (let t = lo; t < hi; t += DAY) {
    const d = new Date(t), xx = x(d.toISOString().slice(0, 10));
    const iso = d.toISOString().slice(0, 10), wd = (d.getUTCDay() + 6) % 7;  // calendar days: 0 = Monday
    if (V.hol && hol.has(iso) && ppd >= 2) g += `<rect x="${xx}" width="${ppd}" height="${H}" class="hol"><title>Libur ${tgl(iso)}</title></rect>`;
    else if (V.we && ppd >= 7 && !cal.days.includes(wd)) g += `<rect x="${xx}" width="${ppd}" height="${H}" class="we"/>`;
    if (scale === "hour") { const w = S.tl.workhours || {}, h = (x) => { const [a, b] = x.split(":"); return +a + b / 60; }; g += `<rect x="${xx}" width="${h(w.start || "09:00") * 10}" height="${H}" class="off"/><rect x="${xx + h(w.end || "18:00") * 10}" width="${(24 - h(w.end || "18:00")) * 10}" height="${H}" class="off"/><line x1="${xx}" y1="0" x2="${xx}" y2="${H}" class="gl v"/>`; }
    if (((scale === "week" || scale === "day") && wkStart(d)) || (scale === "month" && d.getUTCDate() === 1) || (scale === "quarter" && d.getUTCDate() === 1 && d.getUTCMonth() % 3 === 0) || (scale === "year" && d.getUTCDate() === 1 && !d.getUTCMonth()))
      g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${H}" class="gl v"/>`;
  }
  tasks.forEach((t, i) => {
    const y = i * R, pct = Math.max(0, Math.min(100, t.pct || 0)), late = V.late && stateOf(t) === "late", bh = sp || !V.act ? RH - 6 : Math.round((RH - 6) * 0.62), ty = y + 3 + bh / 2 + 4;
    if (t.start && t.finish && !t.custom?._hidebar) {  // Task Information > Hide Bar
      const x0 = x(t.start), w = Math.max(4, x(t.finish, 1) - x0), tip = `${esc(t.wbs)} ${esc(t.name)}: ${tgl(t.start)} – ${tgl(t.finish)} · ${pc(t.pct)}`;
      if (t.milestone) { const r = Math.min(8, RH / 2 - 2); g += `<path d="M${x0 + 2} ${y + RH / 2 - r}l${r} ${r}-${r} ${r}-${r}-${r}z" class="ms drag" data-id="${t.id}"><title>${tip}</title></path>`; }
      else {
        g += `<rect x="${x0}" y="${y + 3}" width="${w}" height="${bh}" rx="2" data-id="${t.id}" class="plan${t.parent ? " par" : " drag"}${V.crit && critOf(t) ? " crit" : ""}${late ? " late" : ""}"><title>${tip}</title></rect>`;
        if (pct && V.prog) g += `<rect x="${x0}" y="${y + 3}" width="${w * pct / 100}" height="${bh}" rx="2" class="prog"/>`;
        for (const gp of (t.custom?._gaps || "").split(";").filter(Boolean)) { const [a, b] = gp.split("|"), gx = x(a), gw = x(b, 1) - gx;  // MS Project split: dotted pause
          g += `<rect x="${gx}" y="${y + 2}" width="${gw}" height="${bh + 2}" class="splitgap"><title>${tr("Jeda (split)")} ${tgl(a)} – ${tgl(b)}</title></rect><line x1="${gx}" y1="${y + 3 + bh / 2}" x2="${gx + gw}" y2="${y + 3 + bh / 2}" class="splitline"/>`; }
        if (label === "inside") {
          const P = `${Math.round(pct)}%`, txt = {name: t.name, pct: P, pic: t.resource || "", wbs: `${t.wbs} ${t.name}`}[V.text] ?? `${P}${w > 60 ? " — " + t.name : ""}`, fit = Math.min(+V.tchars || 50, Math.floor((w - 8) / ((+V.tsize || 10) * 0.62)));
          if (fit >= 3 && txt) g += `<text x="${x0 + 4}" y="${ty}" class="in">${esc(txt.length > fit ? txt.slice(0, fit - 1) + "…" : txt)}</text>`;
        }
        if (label === "outside") g += `<text x="${x0 + w + 5}" y="${ty}" class="out">${esc(t.wbs)} ${esc(t.name)} (${Math.round(pct)}%)</text>`;
      }
    }
    if (V.base && t.bstart && t.bfinish && !t.milestone) { const x0 = x(t.bstart); g += `<rect x="${x0}" y="${y + RH - 3}" width="${Math.max(3, x(t.bfinish, 1) - x0)}" height="3" class="base"><title>Baseline ${tgl(t.bstart)} – ${tgl(t.bfinish)}</title></rect>`; }
    if (t.astart && V.act) {
      const ae = t.afinish || (pct >= 100 ? t.finish : S.tl.today), x0 = x(t.astart), w = Math.max(4, x(ae, 1) - x0);
      g += `<rect x="${x0}" y="${sp ? y + RH + 4 : y + 4 + bh}" width="${w}" height="${sp ? Math.max(4, RH - 8) : Math.max(3, RH - 7 - bh)}" rx="2" class="act${t.afinish && t.finish && t.afinish > t.finish ? " late" : ""}"><title>ACTUAL ${tgl(t.astart)} – ${t.afinish ? tgl(t.afinish) : "berjalan"}</title></rect>`;
      if (sp && label === "inside" && w > 44 && RH >= 20) g += `<text x="${x0 + 4}" y="${y + RH + RH / 2 + 3}" class="in a">ACTUAL</text>`;
    }
  });
  const row = new Map(tasks.map((t, i) => [t.id, i])), bh0 = sp || !V.act ? RH - 6 : Math.round((RH - 6) * 0.62);
  if (V.deps) tasks.forEach((t, i) => (t.preds || []).forEach((q) => {
    const j = row.get(q.id), a = tasks[j]; if (j == null || !a.start || !t.start) return;
    const x1 = q.type[0] === "F" ? x(a.finish, 1) : x(a.start), y1 = j * R + (sp ? RH / 2 : 3 + bh0 / 2), toS = q.type[1] === "S", x2 = toS ? x(t.start) : x(t.finish, 1), y2 = i * R + (sp ? RH / 2 : 3 + bh0 / 2);
    const mx = toS ? Math.min(x1 + 6, x2 - 6) : Math.max(x1 + 6, x2 + 6);
    g += `<path d="M${x1} ${y1}H${mx}V${y2}H${toS ? x2 - 6 : x2 + 6}" class="dep"/><path d="M${x2} ${y2}l${toS ? -5 : 5} -3v6z" class="arr"/>`;
  }));
  // Deadline markers (MS Project: green down arrow; red when the finish is later)
  tasks.forEach((t, i) => { if (t.deadline && !t.grp) { const xd = x(t.deadline, 1), yd = i * R + 1; g += `<path d="M${xd - 5} ${yd}h10l-5 7z" class="dl${t.finish && t.finish > t.deadline ? " miss" : ""}"><title>Deadline ${tgl(t.deadline)}</title></path>`; } });
  // Status date and progress line (MS Project: Format > Gridlines / Progress Lines)
  const sd = SD(), xs = x(sd, 1);
  if (S.tl.status_date) g += `<line x1="${xs}" y1="0" x2="${xs}" y2="${H}" class="sdl"><title>Status date ${tgl(sd)}</title></line>`;
  if (V.pline) {
    const pts = []; tasks.forEach((t, i) => { if (!t.start || t.grp) return; const yc = i * R + (sp ? RH / 2 : 3 + bh0 / 2), done = (t.pct || 0) >= 100;
      const px = t.start <= sd && !done ? x(t.start) + (x(t.finish, 1) - x(t.start)) * (t.pct || 0) / 100 : xs; pts.push(`${Math.round(px)},${Math.round(yc)}`); });
    if (pts.length) g += `<polyline points="${xs},0 ${pts.join(" ")} ${xs},${H}" class="pline"><title>Progress line per ${tgl(sd)}</title></polyline>`;
  }
  const xt = x(S.tl.today);
  return g + (V.today ? `<line x1="${xt}" y1="0" x2="${xt}" y2="${H}" class="nowl"/>` : "");
}

// table columns (Gantt Excel "Columns" tab): key -> [label, width, PLAN-row value, ACTUAL-row value or null = one cell over both rows]
const costOn = () => (S.tl?.opts?.costs ?? true) !== false;
const COLDEF = {
  start: ["Start", 74, (t) => tglS(t.start), (t) => tglS(t.astart)], finish: ["End", 74, (t) => tglS(t.finish), (t) => tglS(t.afinish)],
  astart: ["Actual Start", 88, (t) => t.astart ? tglS(t.astart) : ""], afinish: ["Actual Finish", 88, (t) => t.afinish ? tglS(t.afinish) : ""],
  deadline: ["Deadline", 80, (t) => t.deadline ? tglS(t.deadline) : ""], warn: ["Peringatan", 150, (t) => warnOf(t).join("; ")],
  slack: ["Total Slack", 76, (t) => t.parent ? "" : slackOf(t) == null ? "" : slackOf(t) + " HK"], crit: ["Kritis", 56, (t) => t.parent ? "" : critOf(t) ? "Ya" : "Tidak"],
  svar: ["Start Var.", 72, (t) => vtxt(wdiff(t.start, t.bstart))], fvar: ["Finish Var.", 72, (t) => vtxt(wdiff(t.finish, t.bfinish))],
  cvar: ["Cost Var.", 96, (t) => t.parent || t.bcost == null ? "" : money(estCost(t) - t.bcost, ""), null, 1],
  dur: ["HK", 40, (t) => t.duration ?? "–"], pct: ["%", 46, (t) => t.pct == null ? "–" : Math.round(t.pct) + "%"],
  resource: ["PIC", 96, (t) => t.resource || ""], priority: ["Prioritas", 80, (t) => t.priority || ""], status: ["Status", 86, (t) => t.parent ? "" : STATE[stateOf(t)]],
  bstart: ["Baseline start", 80, (t) => t.bstart ? tglS(t.bstart) : ""], bfinish: ["Baseline end", 80, (t) => t.bfinish ? tglS(t.bfinish) : ""],
  work: ["Work (jam)", 70, (t) => t.work ?? ""], preds: ["Predecessor", 96, (t) => (t.preds || []).map((p) => `${S.tasks.find((x) => x.id === p.id)?.wbs || "?"}${p.type}${p.lag ? (p.lag > 0 ? "+" : "") + p.lag : ""}`).join(" ")],
  succ: ["Penerus", 80, (t) => succOf(t.id).map((x) => x.wbs).join(", ")],
  bcost: ["Biaya baseline", 96, (t) => t.bcost == null ? "" : money(t.bcost, ""), null, 1], ecost: ["Est. biaya", 96, (t) => t.milestone || t.parent ? "" : money(estCost(t), ""), null, 1],
  labels: ["Label", 110, (t) => labels(t).join(", ")], bucket: ["Bucket", 110, (t) => t.parent ? "" : bucketOf(t)?.name || ""],
  acost: ["Aktual biaya", 96, (t) => t.acost == null ? "" : money(t.acost, ""), null, 1], notes: ["Catatan", 140, (t) => t.notes || ""],
};
function colDef(c) {
  if (c.startsWith("c:")) return (S.tl.custom_cols || []).includes(c.slice(2)) ? [c.slice(2), 96, (t) => (t.custom || {})[c.slice(2)] || ""] : null;
  const d = COLDEF[c]; return d && !(d[4] && !costOn()) ? d : null;
}
function xcols() { return V.cols.filter((c) => colDef(c)); }
function succOf(id) { return S.tasks.filter((x) => (x.preds || []).some((p) => p.id === id)); }
// Actual display (names follow MS Project, see docs/GLOSSARY.md): "tracking" = Plan and Actual on two lines per task
// (Tracking Gantt); "columns" = one line per task, Actual Start / Actual Finish as table columns
const split = () => V.actmode !== "columns", ROWH = () => (split() ? 2 : 1) * RH;
const MENUW = 30, BASEW = () => 230 + (split() ? 56 : 0);
function leftW() { return BASEW() + xcols().reduce((a, c) => a + colDef(c)[1], 0); }
const sortMark = (k) => (V.sort?.key === k ? (V.sort.dir === "desc" ? " ▼" : " ▲") : "");
function left(tasks) {
  const xs = xcols(), sty = `data-wpx="${leftW()}"`, sp = split(), rs = sp ? ' rowspan="2"' : "";
  const cg = `<colgroup><col data-wpx="230">${sp ? '<col data-wpx="56">' : ""}${xs.map((c) => `<col data-wpx="${colDef(c)[1]}">`).join("")}</colgroup>`;
  const head = `<table class="lt" ${sty}>${cg}<thead><tr><th class="c-n"><button type="button" class="link sorth" data-sort="name" title="Urutkan">WBS / Tugas${sortMark("name")}</button></th>${sp ? '<th class="c-t">Tipe</th>' : ""}${xs.map((c) => `<th class="c-x" title="${esc(colDef(c)[0])}">${SORTKEY[c] ? `<button type="button" class="link sorth" data-sort="${c}" title="Urutkan menurut ${esc(colDef(c)[0])}">${esc(colDef(c)[0])}${sortMark(c)}</button>` : esc(colDef(c)[0])}</th>`).join("")}</tr></thead></table>`;
  const ncol = 1 + (sp ? 1 : 0) + xs.length;
  const rows = tasks.map((t) => {
    if (t.grp) return `<tr class="r1 grp"><td colspan="${ncol}"${rs}>${esc(t.name)}</td></tr>${sp ? '<tr class="r2 grp"></tr>' : ""}`;
    const chev = t.parent ? `<button type="button" class="link tog" data-id="${t.id}" aria-label="Lipat / buka">${S.fold.has(t.id) ? "▶" : "▼"}</button>` : `<span class="tsp"></span>`;
    const dots = canEdit() ? `<button type="button" class="link dots" data-id="${t.id}" title="Aksi tugas" aria-label="Aksi tugas ${esc(t.wbs)}" aria-haspopup="true">⋮</button>` : "";
    const cls = `row-${t.id} ${t.parent ? "par" : ""}${t.custom?._inactive ? " inactive" : ""}`, st = stateOf(t);
    const cell = (c) => { const d = colDef(c), v = String(d[2](t)); const extra = c === "pct" ? (st === "late" ? " bad" : st === "done" ? " good" : "") : c === "priority" && t.priority ? ` pr-${t.priority.toLowerCase()}` : c === "status" && !t.parent ? ` st-${st}` : "";
      const ed = cellKind(t, c) ? ` data-c="${c}" data-id="${t.id}"` : "";
      return sp && d[3] ? `<td class="c-x${extra}"${ed}>${esc(v)}</td>` : `<td class="c-x${extra}"${rs}${ed} title="${esc(v)}">${esc(v)}</td>`; };
    const name = `<td class="c-n l${Math.min(5, t.level)}"${rs}><span class="nm">${chev}<span class="wbs">${esc(t.wbs)}</span>${t.milestone ? "◆ " : ""}${warnOf(t).length ? `<span class="warn" title="${esc(warnOf(t).join("; "))}" aria-label="Peringatan: ${esc(warnOf(t).join("; "))}">⚠</span>` : ""}<button type="button" class="link open" data-id="${t.id}" title="${esc(t.name)}">${esc(t.name)}</button></span>${dots}</td>`;
    if (!sp) return `<tr class="r1 one ${cls}">${name}${xs.map(cell).join("")}</tr>`;
    return `<tr class="r1 ${cls}">${name}<td class="c-t plan">PLAN</td>${xs.map(cell).join("")}</tr>`
      + `<tr class="r2 ${cls}"><td class="c-t act">ACTUAL</td>${xs.filter((c) => colDef(c)[3]).map((c) => { const a = {start: "astart", finish: "afinish"}[c]; return `<td class="c-x muted"${a && cellKind(t, a) ? ` data-c="${a}" data-id="${t.id}"` : ""}>${esc(String(colDef(c)[3](t)))}</td>`; }).join("")}</tr>`;
  }).join("");
  return [head, `<table class="lt" ${sty}>${cg}<tbody>${rows}</tbody></table>`];
}

// row menu (⋮): Outdent / Indent / Move Up / Move Down / mark complete (MS Project names in docs/GLOSSARY.md)
const ROWOPS = [["out", "←", "Outdent — naikkan level (jadi induk)"], ["in", "→", "Indent — turunkan level (jadi sub-tugas)"], ["up", "↑", "Pindah ke atas"], ["down", "↓", "Pindah ke bawah"]];
function rowMenu(btn) {
  const t = S.tasks.find((x) => x.id === +btn.dataset.id), m = $("#row-menu");
  m.innerHTML = ROWOPS.map(([k, i, l]) => `<button type="button" role="menuitem" data-op="${k}" data-id="${t.id}"><span class="mi">${i}</span>${l}</button>`).join("")
    + (t.parent ? "" : `<div class="mrow">${[0, 25, 50, 75, 100].map((v) => `<button type="button" role="menuitem" data-pct="${v}" data-id="${t.id}" title="${v}% Complete">${v}%</button>`).join("")}</div>`
      + `<button type="button" role="menuitem" data-track="${t.id}"><span class="mi">⏱</span>Mark on Track (progres sampai hari ini)</button>`)
    + `<button type="button" role="menuitem" data-base="${t.id}"><span class="mi">▭</span>Set Baseline tugas ini</button>`
    + (t.parent ? "" : `<button type="button" role="menuitem" data-done="${t.id}"><span class="mi">✓</span>${(t.pct || 0) >= 100 ? "Tandai belum selesai" : "Tandai selesai"}</button>`)
    + `<button type="button" role="menuitem" data-edit="${t.id}"><span class="mi">✎</span>Ubah tugas…</button>`;
  const r = btn.getBoundingClientRect(); m.style.top = (Math.min(innerHeight - 230, r.bottom + 2) + scrollY) + "px"; m.style.left = Math.min(innerWidth - 270, r.left + scrollX) + "px";
  m.hidden = false; m.querySelector("button").focus();
}
async function rowMenuClick(e) {
  const b = e.target.closest("button"); if (!b) return; $("#row-menu").hidden = true;
  try {
    if (b.dataset.op) { const r = await api(`/api/timelines/${S.tl.id}/tasks/${b.dataset.id}/move`, {op: b.dataset.op}); if (r.ok) await refresh(); }
    if (b.dataset.edit) openTask(+b.dataset.edit);
    const T = (id) => S.tasks.find((x) => x.id === +id), put = async (t, fields) => { await api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields}, "PATCH"); await refresh(); };
    if (b.dataset.pct) { const t = T(b.dataset.id), v = +b.dataset.pct; await put(t, {pct: v, astart: v ? t.astart || t.start : t.astart, afinish: v >= 100 ? t.afinish || (S.tl.today < t.finish ? S.tl.today : t.finish) : null, status: v >= 100 ? "Completed" : ""}); }
    if (b.dataset.track) {  // MS Project "Mark on Track": progress as scheduled up to today
      const t = T(b.dataset.track), td = SD(), span = Math.max(1, ms(t.finish) - ms(t.start) + 864e5), done = Math.max(0, Math.min(span, ms(td) - ms(t.start) + 864e5));
      const v = Math.round(done / span * 100); await put(t, {pct: v, astart: v ? t.astart || t.start : null, afinish: v >= 100 ? t.finish : null});
    }
    if (b.dataset.base) { await api(`/api/timelines/${S.tl.id}/baseline`, {ids: [+b.dataset.base]}); await refresh(); toast("Baseline tugas disimpan"); }
    if (b.dataset.done) {
      const t = S.tasks.find((x) => x.id === +b.dataset.done), on = (t.pct || 0) < 100;
      const fields = on ? {pct: 100, status: "Completed", astart: t.astart || t.start, afinish: t.afinish || (S.tl.today < t.finish ? S.tl.today : t.finish)} : {pct: 0, status: "", afinish: null};
      await api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields}, "PATCH"); await refresh();
    }
  } catch (err) { toast(err.message, true); if (err.status === 409) refresh(); }
}

function gantt() {
  const tasks = arrange(visible()), scale = $("#scale").value, ppd = SCALE[scale];
  if (!S.tasks.length) return `<p class="muted empty">Belum ada tugas.${canEdit() ? " Tambah dengan + Tugas." : ""}</p>`;
  const dates = S.tasks.flatMap((t) => [t.start, t.finish, t.astart, t.afinish]).filter(Boolean).concat(S.tl.today);
  const pad = {hour: 2, day: 7, week: 14, month: 31, quarter: 92, year: 366}[scale];
  const lo = Math.min(...dates.map(ms)) - pad * DAY, hi = Math.max(...dates.map(ms)) + 2 * pad * DAY;
  const x = (iso, end) => ((ms(iso) - lo) / DAY + (end ? 1 : 0)) * ppd, W = Math.round((hi - lo) / DAY * ppd) + 320, H = tasks.length * ROWH(); S.lo = lo; S.ppd = ppd;
  S.todayX = x(S.tl.today); S.leftW = leftW();
  const [lh, lb] = left(tasks);
  return `<div class="g"><div class="hrow"><div class="lh">${lh}</div><div><svg width="${W}" height="${HEAD}" aria-hidden="true">${header(lo, hi, x, scale, W)}</svg></div></div>`
    + `<div class="brow"><div class="lb">${lb}</div><div><svg width="${W}" height="${H}" role="img" aria-label="Gantt ${esc(S.tl.name)}">${body(tasks, lo, hi, x, scale, W)}</svg></div></div></div>`;
}

// In-cell editing (as in the MS Project Gantt Chart table): click a cell, type, Enter or Tab saves, Esc cancels.
// Double-click a row opens Task Information.
const CELL = {name: "text", start: "date", finish: "date", astart: "date", afinish: "date", bstart: "date", bfinish: "date", deadline: "date",
  dur: "num", pct: "num", resource: "text", priority: "select", work: "num", bcost: "num", acost: "num", notes: "text", preds: "text"};
function cellKind(t, c) {
  if (!canEdit() || !t || t.grp) return null;
  if (t.parent && ["start", "finish", "dur", "pct"].includes(c)) return null;
  if (t.milestone && c === "dur") return null;
  return c.startsWith("c:") ? "text" : CELL[c] || null;
}
function cellRaw(t, c) {
  if (c === "dur") return t.duration ?? "";
  if (c === "preds") return (t.preds || []).map((p) => `${S.tasks.find((x) => x.id === p.id)?.wbs || "?"}${p.type === "FS" && !p.lag ? "" : p.type}${p.lag ? (p.lag > 0 ? "+" : "") + p.lag : ""}`).join(" ");
  if (c.startsWith("c:")) return (t.custom || {})[c.slice(2)] || "";
  return t[c] ?? "";
}
function cellFields(t, c, v) {
  v = String(v).trim();
  if (c === "dur") return {duration: +v || 1};
  if (["pct", "work", "bcost", "acost"].includes(c)) return {[c]: v === "" ? null : +v};
  if (c === "preds") {
    const preds = v ? v.split(/[\s,;]+/).map((x) => {
      const m = x.match(/^([\d.]+?)(FS|SS|FF|SF)?([+-]\d+)?(d|hk)?$/i), p = m && S.tasks.find((y) => y.wbs === m[1]);
      if (!p) throw new Error(tr("Predecessor tidak dikenal") + `: ${x}`);
      return {id: p.id, type: (m[2] || "FS").toUpperCase(), lag: +(m[3] || 0)};
    }) : [];
    return {preds};
  }
  if (c.startsWith("c:")) { const cu = {...(t.custom || {})}; if (v) cu[c.slice(2)] = v; else delete cu[c.slice(2)]; return {custom: cu}; }
  if (c === "name" && !v) throw new Error(tr("Nama tugas wajib diisi"));
  return {[c]: v || null};
}
function cellEdit(td, id, c) {
  const t = S.tasks.find((x) => x.id === id), kind = cellKind(t, c); if (!kind || S.cell) return;
  const old = String(cellRaw(t, c)); if (c === "resource") picList();
  const el = kind === "select" ? document.createElement("select") : document.createElement("input");
  if (kind === "select") el.innerHTML = S.tl.priorities.map((p) => `<option value="${esc(p)}">${esc(p || tr("(tanpa prioritas)"))}</option>`).join("");
  else el.type = kind === "date" ? "date" : kind === "num" ? "number" : "text";
  if (c === "resource") el.setAttribute("list", "pic-list");
  el.value = old; el.className = "cell-ed"; el.setAttribute("aria-label", c);
  S.cell = {id, c}; td.classList.add("editing"); td.dataset.html = td.innerHTML; td.textContent = ""; td.append(el); el.focus(); el.select?.();
  let done = false;
  const finish = async (save, move) => {
    if (done) return; done = true;
    const v = el.value; S.cell = null;
    if (save && v !== old) {
      try { await api(`/api/timelines/${S.tl.id}/tasks/${id}`, {version: t.version, fields: cellFields(t, c, v)}, "PATCH"); }
      catch (err) { toast(err.message, true); }
    }
    await refresh(); render();
    if (move) {  // Tab / Shift+Tab: next editable cell in the row; Enter: same column, next row (MS Project)
      const tds = [...document.querySelectorAll(`#gantt tr.row-${id} [data-c]`)], i = tds.findIndex((x) => x.dataset.c === c);
      let n = null;
      if (move === "down") { const list = arrange(visible()).filter((x) => !x.grp), k = list.findIndex((x) => x.id === id), nx = list[k + 1]; n = nx && document.querySelector(`#gantt tr.row-${nx.id} [data-c="${c}"]`); if (nx) selectTask(nx.id); }
      else n = tds[i + (move === "prev" ? -1 : 1)];
      if (n) cellEdit(n, +n.dataset.id, n.dataset.c);
    }
  };
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
    else if (e.key === "Enter") { e.preventDefault(); finish(true, "down"); }
    else if (e.key === "Tab") { e.preventDefault(); finish(true, e.shiftKey ? "prev" : "next"); }
  });
  el.addEventListener("blur", () => setTimeout(() => finish(true), 0));
  if (kind === "select") el.addEventListener("change", () => el.blur());
}

function render() {
  if (S.cell) return;  // a cell is being edited: the refresh after saving draws the new state
  if (!S.tl) return;
  $("#tl-name").textContent = S.tl.name; $("#crumb").textContent = "› " + S.tl.name;
  $("#tl-role").textContent = S.tl.role;
  $("#edit-tools").hidden = $("#baseline-btn").hidden = $("#undo-btn").hidden = $("#redo-btn").hidden = !canEdit(); $("#share-btn").hidden = S.tl.role !== "owner";
  $("#tl-lead").textContent = S.tl.lead ? `Lead: ${S.tl.lead}` : "";
  const names = new Set((S.tl.resources || []).map((r) => r.name)); S.tasks.forEach((t) => (t.resource || "").split(/[,;]/).forEach((x) => { if (x.trim()) names.add(x.trim()); }));
  const rsel = $("#res"), rv = rsel.value; rsel.innerHTML = `<option value="">Semua PIC / resource</option>` + [...names].sort().map((n) => `<option>${esc(n)}</option>`).join(""); rsel.value = names.has(rv) ? rv : "";
  const ls = new Set(S.tasks.flatMap(labels)), lsel = $("#flabel"), lv = lsel.value;
  lsel.innerHTML = `<option value="">${tr("Semua label")}</option>` + [...ls].sort().map((n) => `<option>${esc(n)}</option>`).join(""); lsel.value = ls.has(lv) ? lv : "";
  const gsel = $("#fgoal"), gv = gsel.value; gsel.innerHTML = `<option value="">${tr("Semua goal")}</option>` + (S.goals || []).map((g) => `<option value="${g.id}">${esc(g.name)}</option>`).join(""); gsel.value = (S.goals || []).some((g) => String(g.id) === gv) ? gv : "";
  const bs = S.tasks.filter(isBucket), bsel = $("#fbucket"), bv = bsel.value;
  bsel.innerHTML = `<option value="">${tr("Semua bucket")}</option>` + bs.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join(""); bsel.value = bs.some((b) => String(b.id) === bv) ? bv : "";
  if (S.critRev !== S.tl.rev) { S.critRev = S.tl.rev; loadCrit(); }
  kpis();
  const mode = MODES[V.mode] ? V.mode : "gantt";
  document.querySelectorAll("#modes [data-mode]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.mode === mode)));
  document.querySelectorAll(".gantt-only").forEach((e) => { e.hidden = mode !== "gantt"; }); $("#bgroup").hidden = mode !== "board";
  $("#gantt").classList.toggle("alt", mode !== "gantt");
  if (mode !== "gantt") { $("#gantt").innerHTML = MODES[mode](); paint($("#gantt")); peers(); return; }
  const g = $("#gantt"), sx = g.scrollLeft, sy = g.scrollTop;
  g.innerHTML = gantt(); paint(g); g.scrollLeft = sx; g.scrollTop = sy; if (S.sel) selectTask(S.sel); undoButtons();
  peers();
}
const tr = (x) => trUI(x);  // English from static/i18n.js when the language is English
// ---- Planner-style views (Microsoft Planner / Project for the web): Board, Calendar, Charts; Gantt is the Grid ----
const ST_ORDER = ["planned", "progress", "late", "done"], ST_EN = {planned: "Belum mulai", progress: "Berjalan", late: "Terlambat", done: "Selesai"};
// a "card" is a Planner task: level 1 under a bucket (top-level summary), or a top-level task without children;
// deeper sub-tasks are its checklist
const isBucket = (t) => t.level === 0 && (t.parent || t.custom?._bucket);
const leaves = () => visible().filter((t) => t.level === 1 || (t.level === 0 && !isBucket(t)));
const checklist = (t) => { const i = S.tasks.indexOf(t), out = []; for (const k of S.tasks.slice(i + 1)) { if (k.level <= t.level) break; out.push(k); } return out; };
const bucketOf = (t) => { let p = null; for (const x of S.tasks) { if (x.pos > t.pos) break; if (x.level === 0 && x.parent) p = x; } return t.level === 0 ? null : p; };
const initials = (n) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const people = (t) => (t.resource || "").split(/[,;]/).map((x) => x.trim()).filter(Boolean);
const BGROUP = {
  bucket: (t) => { const b = bucketOf(t); return b ? [b.id, `${b.wbs} ${b.name}`] : [0, tr("Tanpa tugas induk")]; },
  state: (t) => [ST_ORDER.indexOf(stateOf(t)), tr(ST_EN[stateOf(t)])],
  priority: (t) => [PRANK[t.priority] ?? 9, t.priority || tr("Tanpa prioritas")],
  resource: (t) => { const p = people(t)[0]; return [p || "~", p || tr("Tanpa PIC")]; },
  label: (t) => { const l = labels(t)[0]; return [l || "~", l || tr("Tanpa label")]; },
  due: (t) => { const k = dueOf(t), o = ["late", "today", "tomorrow", "week", "next", "later", "past", "none"]; return [o.indexOf(k), tr(DUE_LBL[k])]; },
};
const DUE_LBL = {late: "Terlambat", today: "Hari ini", tomorrow: "Besok", week: "Minggu ini", next: "Minggu depan", later: "Nanti", past: "Sudah lewat", none: "Tanpa tanggal"};
const labels = (t) => String(t.custom?._labels || "").split(",").map((x) => x.trim()).filter(Boolean);
const labelHue = (l) => [...l].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
function card(t) {
  const st = stateOf(t), w = warnOf(t), ps = people(t), b = bucketOf(t), cl = checklist(t), cld = cl.filter((k) => (k.pct || 0) >= 100).length;
  return `<article class="bcard st-${st}" draggable="${canEdit() && ["state", "priority"].includes(V.bgroup || "bucket")}" data-id="${t.id}" tabindex="0">
    <div class="bc-top"><button type="button" class="bc-chk st-${st}" data-done="${t.id}" title="${esc(tr(st === "done" ? "Tandai belum selesai" : "Tandai selesai"))}" aria-label="${esc(tr(st === "done" ? "Tandai belum selesai" : "Tandai selesai"))}" aria-pressed="${st === "done"}" ${canEdit() && !t.parent ? "" : "disabled"}>${st === "done" ? "✓" : ""}</button>
      <button type="button" class="link open bc-name" data-id="${t.id}" data-rename="${t.id}">${t.milestone ? "◆ " : ""}${esc(t.name)}</button></div>
    ${b && (V.bgroup || "bucket") !== "bucket" ? `<div class="small muted bc-sub">${esc(b.name)}</div>` : ""}
    ${t.notes && t.custom?._shownotes !== "0" ? `<div class="small muted bc-notes">${richText(t.notes.slice(0, 160) + (t.notes.length > 160 ? "…" : ""))}</div>` : ""}
    ${labels(t).length ? `<div class="bc-labels">${labels(t).map((l) => `<span class="tlabel" data-hue="${labelHue(l)}">${esc(l)}</span>`).join("")}</div>` : ""}
    ${cl.length ? `<ul class="bc-cl">${cl.slice(0, 3).map((k) => `<li class="${(k.pct || 0) >= 100 ? "ok" : ""}"><button type="button" class="link bc-tick" data-done="${k.id}" aria-pressed="${(k.pct || 0) >= 100}" aria-label="${esc(tr("Centang"))} ${esc(k.name)}" ${canEdit() ? "" : "disabled"}>${(k.pct || 0) >= 100 ? "✓" : "○"}</button> ${esc(k.name)}</li>`).join("")}</ul>` : ""}
    <div class="bc-meta">${t.priority && t.priority !== "NORMAL" ? `<span class="bc-prio p-${t.priority.toLowerCase()}" title="${esc(tr("Prioritas"))} ${esc(t.priority)}">${t.priority === "CRITICAL" ? "‼" : t.priority === "HIGH" ? "!" : "↓"}</span>` : ""}
      <span class="bc-pct"><i data-wpx="${Math.round((t.pct || 0) * 0.6)}"></i></span><span class="small">${Math.round(t.pct || 0)}%</span>
      ${w.length ? `<span class="warn" title="${esc(w.join("; "))}">⚠</span>` : ""}${t.notes ? `<span class="small muted" title="${esc(tr("Catatan"))}">✎</span>` : ""}${t.custom?._repeat ? `<span class="small" title="${esc(tr("Berulang"))}">🔁</span>` : ""}${cl.length ? `<span class="small" title="${esc(tr("Checklist"))}">☑ ${cld} / ${cl.length}</span>` : ""}</div>
    <div class="bc-foot"><span class="bc-date${st === "late" ? " late" : ""}">${t.finish ? "📅 " + tglS(t.finish) : ""}</span>
      <span class="bc-av">${ps.slice(0, 3).map((p) => `<span class="av" title="${esc(p)}">${esc(initials(p))}</span>`).join("")}${ps.length > 3 ? `<span class="av more">+${ps.length - 3}</span>` : ""}</span></div></article>`;
}
function board() {
  const key = V.bgroup || "bucket", f = BGROUP[key], cols = new Map();
  if (key === "state") ST_ORDER.forEach((k, i) => cols.set(i, {label: tr(ST_EN[k]), val: k, items: []}));
  if (key === "priority") ["CRITICAL", "HIGH", "NORMAL", "LOW"].forEach((k, i) => cols.set(i, {label: k, val: k, items: []}));
  if (key === "bucket") S.tasks.filter(isBucket).forEach((b) => cols.set(b.id, {label: `${b.wbs} ${b.name}`, val: b.id, items: []}));
  leaves().forEach((t) => { const [k, label] = f(t); if (!cols.has(k)) cols.set(k, {label, val: k, items: []}); cols.get(k).items.push(t); });
  const order = [...cols.entries()]; if (key === "resource") order.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
  if (key === "bucket") order.sort((a, b) => (a[0] === 0) - (b[0] === 0));
  if (key === "due" || key === "priority" || key === "state") order.sort((a, b) => a[0] - b[0]);
  const addB = key === "bucket" && canEdit() ? `<div class="bcol bcol-add"><button type="button" class="primary" data-addbucket="1">${tr("Tambah bucket baru")}</button></div>` : "";
  if (!order.length && !addB) return `<p class="muted pad">${tr("Tidak ada tugas yang cocok dengan filter.")}</p>`;
  return `<div class="board">${order.map(([, c]) => { const open = c.items.filter((t) => stateOf(t) !== "done"), done = c.items.filter((t) => stateOf(t) === "done");
    const bk = key === "bucket" && c.val && canEdit();
    return `<section class="bcol" data-val="${esc(String(c.val))}" role="group" aria-label="${esc(c.label)}, ${c.items.length} ${tr("tugas")}"><h3>${bk ? `<button type="button" class="link bname" data-rename="${c.val}" title="${esc(tr("Ganti nama"))}">${esc(c.label)}</button>` : esc(c.label)} <span class="muted">(${c.items.length})</span>${bk ? `<button type="button" class="link bmenu" data-bmenu="${c.val}" aria-label="${esc(tr("Opsi lainnya"))}" aria-haspopup="menu">⋯</button>` : ""}</h3>
      ${key === "bucket" && canEdit() ? `<button type="button" class="link addtask" data-addtask="${esc(String(c.val))}">＋ ${tr("Tambah tugas")}</button>` : ""}
      <div class="bcol-scroll"><div class="bcol-list">${(key === "state" ? c.items : open).map(card).join("")}</div>
      ${key !== "state" && done.length ? `<details class="bdone"><summary>${tr("Tugas selesai")} <span class="muted">${done.length}</span></summary>${done.map(card).join("")}</details>` : ""}</div></section>`; }).join("")}${addB}</div>`;
}
// Planner repeat engine, mirrored from plan.occurrences (server) for the calendar preview of future occurrences
function occurrences(start, finish, rule, from, to) {
  const [unit, n0] = String(rule || "").split(":"), n = +n0 || 1, out = []; if (!unit || !finish) return out;
  const p = (x) => new Date(x + "T00:00:00Z"), iso = (d) => d.toISOString().slice(0, 10), f = p(finish), gap = f - p(start || finish);
  const step = (k) => { const d = new Date(f);
    if (unit === "daily") d.setUTCDate(d.getUTCDate() + n * k); else if (unit === "weekly") d.setUTCDate(d.getUTCDate() + 7 * n * k);
    else if (unit === "weekdays") { for (let i = 0; i < n * k; i++) { d.setUTCDate(d.getUTCDate() + 1); while ([0, 6].includes(d.getUTCDay())) d.setUTCDate(d.getUTCDate() + 1); } }
    else { const months = n * k * (unit === "yearly" ? 12 : 1), day = d.getUTCDate(); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + months); d.setUTCDate(Math.min(day, new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate())); }
    return d; };
  for (let k = 1; k <= 400; k++) { const nf = step(k), ns = new Date(nf - gap); if (iso(ns) > to) break; if (iso(nf) >= from) out.push([iso(ns), iso(nf)]); }
  return out;
}
function calendar() {
  const week = V.calweek, today = S.tl.today || "", iso = (d) => d.toISOString().slice(0, 10);
  const anchor = S.calDay || today, ad = new Date(anchor + "T00:00:00Z"), ym = anchor.slice(0, 7), [y, m] = ym.split("-").map(Number);
  const first = week ? ad : new Date(Date.UTC(y, m - 1, 1));
  const start = new Date(first); start.setUTCDate(start.getUTCDate() - ((first.getUTCDay() + 6) % 7));  // weeks start Monday
  const real = leaves().filter((t) => t.start && t.finish), hol = new Set(S.tl.calendar?.holidays || []);
  const span0 = iso(start), end = new Date(start); end.setUTCDate(end.getUTCDate() + (week ? 6 : 41)); const span1 = iso(end);
  const ghosts = V.calfuture === false ? [] : real.filter((t) => t.custom?._repeat && stateOf(t) !== "done")
    .flatMap((t) => occurrences(t.start, t.finish, t.custom._repeat, span0, span1).map(([s0, f0]) => ({...t, start: s0, finish: f0, ghost: true})));
  const items = real.concat(ghosts), MAX = week ? 12 : 4;
  let weeks = "";
  for (let w = 0; w < (week ? 1 : 6); w++) {
    const days = [...Array(7)].map((_, i) => { const d = new Date(start); d.setUTCDate(start.getUTCDate() + w * 7 + i); return iso(d); });
    if (!week && w && days[0].slice(0, 7) !== ym) break;
    const lo = days[0], hi = days[6], lanes = [];
    const bars = items.filter((t) => t.start <= hi && t.finish >= lo).sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : 0)).map((t) => {
      const a = Math.max(0, days.indexOf(t.start < lo ? lo : t.start)), z = days.indexOf(t.finish > hi ? hi : t.finish);
      let lane = lanes.findIndex((e) => e < a); if (lane < 0) { lane = lanes.length; lanes.push(-1); } lanes[lane] = z;
      return {t, a, z, lane};
    });
    const more = days.map((_, i) => bars.filter((b) => b.lane >= MAX && b.a <= i && b.z >= i).length);
    weeks += `<div class="cw${week ? " cw-week" : ""}" data-lanes="${Math.min(lanes.length, MAX)}"><div class="cw-days">${days.map((d, i) => `<div class="cd${!week && d.slice(0, 7) !== ym ? " out" : ""}${d === today ? " now" : ""}${hol.has(d) ? " hol" : ""}"><span class="cdn">${week ? `${tr(["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"][i])} ` : ""}${+d.slice(8)}</span>${more[i] ? `<span class="small muted cmore">+${more[i]} ${tr("lagi")}</span>` : ""}</div>`).join("")}</div>
      ${bars.filter((b) => b.lane < MAX).map(({t, a, z, lane}) => `<button type="button" class="link open cbar st-${t.ghost ? "planned" : stateOf(t)}${t.milestone ? " ms" : ""}${t.ghost ? " cghost" : ""}" data-id="${t.id}" data-col="${a}" data-span="${z - a + 1}" data-lane="${lane}" title="${esc(t.name)} · ${tgl(t.start)} – ${tgl(t.finish)}${t.ghost ? ` · ${tr("Kejadian mendatang")}` : ""}">${t.ghost ? "🔁 " : t.milestone ? "◆ " : ""}${esc(t.name)}</button>`).join("")}</div>`;
  }
  const dn = week ? "" : `<div class="cal-head">${["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"].map((d) => `<div>${tr(d)}</div>`).join("")}</div>`;
  const title = week ? `${tgl(lo0(start))} – ${tgl(span1)}` : `${BLN[m - 1]} ${y}`;
  const nodate = leaves().filter((t) => !t.start && !t.finish);
  const side = `<aside class="cal-nodate" aria-label="${esc(tr("Tanpa tanggal"))}"><h3>${tr("Tanpa tanggal")} <span class="muted">(${nodate.length})</span></h3>
    ${canEdit() ? `<button type="button" class="link addtask" data-addtask="" data-nodate="1">＋ ${tr("Tambah tugas")}</button>` : ""}
    <div class="bcol-list">${nodate.map((t) => `<button type="button" class="link open cnd" data-id="${t.id}">${esc(t.name)}</button>`).join("") || `<p class="small muted">${tr("Semua tugas sudah bertanggal.")}</p>`}</div></aside>`;
  return `<div class="cal-wrap"><div class="cal"><div class="cal-bar"><button type="button" class="ghost" data-cal="today">${tr("Hari ini")}</button><button type="button" class="ghost icon" data-cal="-1" aria-label="${tr(week ? "Minggu sebelumnya" : "Bulan sebelumnya")}">‹</button><button type="button" class="ghost icon" data-cal="1" aria-label="${tr(week ? "Minggu berikutnya" : "Bulan berikutnya")}">›</button><strong>${title}</strong>
    <span class="seg cal-seg" role="group" aria-label="${esc(tr("Tampilan kalender"))}"><button type="button" class="ghost${week ? "" : " on"}" data-calmode="month" aria-pressed="${!week}">${tr("Bulan")}</button><button type="button" class="ghost${week ? " on" : ""}" data-calmode="week" aria-pressed="${!!week}">${tr("Pekan")}</button></span>
    <label class="small"><input type="checkbox" data-calfuture ${V.calfuture === false ? "" : "checked"}> ${tr("Tampilkan tugas berulang mendatang")}</label></div>${dn}${weeks}</div>${side}</div>`;
}
function lo0(d) { return d.toISOString().slice(0, 10); }
function stacked(title, rows) {  // rows: [[label, {planned, progress, late, done}]]
  const max = Math.max(1, ...rows.map(([, c]) => ST_ORDER.reduce((s, k) => s + c[k], 0))), H = 180, bw = 34, gap = 22, W = Math.max(320, rows.length * (bw + gap) + 50);
  let g = ""; for (let i = 0; i <= 4; i++) { const v = Math.round(max * i / 4), yy = H - (H * v / max) + 10; g += `<line x1="36" x2="${W}" y1="${yy}" y2="${yy}" class="cg"/><text x="30" y="${yy + 4}" class="ct" text-anchor="end">${v}</text>`; }
  rows.forEach(([label, c], i) => { let y0 = H + 10; const x = 46 + i * (bw + gap);
    ST_ORDER.forEach((k) => { if (!c[k]) return; const h = H * c[k] / max; y0 -= h; g += `<rect x="${x}" y="${y0}" width="${bw}" height="${h}" class="cs st-${k}"><title>${esc(label)} · ${esc(tr(ST_EN[k]))}: ${c[k]}</title></rect>`; });
    g += `<text x="${x + bw / 2}" y="${H + 26}" class="ct" text-anchor="middle"><title>${esc(label)}</title>${esc(label.length > 9 ? label.slice(0, 8) + "…" : label)}</text>`; });
  return `<section class="chart"><h3>${esc(title)}</h3><div class="chart-scroll"><svg viewBox="0 0 ${W} ${H + 36}" width="${W}" height="${H + 36}" role="img" aria-label="${esc(title)}">${g}</svg></div></section>`;
}
function charts() {
  const ts = leaves(), cnt = () => ({planned: 0, progress: 0, late: 0, done: 0}), tot = cnt(); ts.forEach((t) => tot[stateOf(t)]++);
  const by = (f) => { const m = new Map(); ts.forEach((t) => [].concat(f(t)).forEach((k) => { if (!m.has(k)) m.set(k, cnt()); m.get(k)[stateOf(t)]++; })); return [...m.entries()]; };
  const n = ts.length || 1, R = 70, C = 2 * Math.PI * R; let off = 0, ring = "";
  ST_ORDER.forEach((k) => { const l = C * tot[k] / n; if (tot[k]) ring += `<circle r="${R}" cx="100" cy="100" class="cs st-${k}" fill="none" stroke-width="26" stroke-dasharray="${l} ${C - l}" stroke-dashoffset="${-off}" transform="rotate(-90 100 100)"><title>${esc(tr(ST_EN[k]))}: ${tot[k]}</title></circle>`; off += l; });
  const left = ts.length - tot.done, legend = `<p class="clegend">${ST_ORDER.map((k) => `<span><i class="cs-k st-${k}"></i>${esc(tr(ST_EN[k]))} ${tot[k]}</span>`).join("")}</p>`;
  const prio = by((t) => t.priority || "NORMAL").sort((a, b) => (PRANK[a[0]] ?? 9) - (PRANK[b[0]] ?? 9));
  const bucket = by((t) => { const b = bucketOf(t); return b ? b.name : tr("Tanpa tugas induk"); }), pic = by((t) => (people(t).length ? people(t) : [tr("Belum ditugaskan")])).sort((a, b) => a[0].localeCompare(b[0]));
  return `<div class="charts"><section class="chart"><h3>${tr("Status")}</h3><svg viewBox="0 0 200 200" width="200" height="200" role="img" aria-label="${tr("Status")}">${ring}<text x="100" y="98" text-anchor="middle" class="cbig">${left}</text><text x="100" y="120" text-anchor="middle" class="ct">${tr("tugas tersisa")}</text></svg>${legend}</section>
    ${stacked(tr("Prioritas"), prio)}${stacked(tr("Tugas induk (bucket)"), bucket)}${stacked(tr("PIC / anggota"), pic)}</div>`;
}
// MS Project Network Diagram: one box per task (ID, name, start, finish, duration, resource), columns by dependency depth,
// arrows for the dependencies, critical tasks in red; summary tasks left out (as the default MS Project filter)
function network() {
  const ts = leaves().filter((t) => t.start), byId = new Map(ts.map((t) => [t.id, t])), col = new Map();
  const depth = (t, seen = new Set()) => { if (col.has(t.id)) return col.get(t.id); if (seen.has(t.id)) return 0; seen.add(t.id);
    const d = Math.max(-1, ...(t.preds || []).map((p) => byId.get(p.id)).filter(Boolean).map((q) => depth(q, seen))) + 1; col.set(t.id, d); return d; };
  ts.forEach((t) => depth(t));
  if (!ts.length) return `<p class="muted pad">${tr("Belum ada tugas bertanggal.")}</p>`;
  const cols = [], BW = 260, BH = 92, GX = 60, GY = 24, pos = new Map();
  ts.forEach((t) => { (cols[col.get(t.id)] ||= []).push(t); });
  cols.forEach((list, c) => list.sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : a.pos - b.pos)).forEach((t, r) => pos.set(t.id, [20 + c * (BW + GX), 20 + r * (BH + GY)])));
  const W = 40 + cols.length * (BW + GX), H = 40 + Math.max(...cols.map((l) => l.length)) * (BH + GY);
  let g = `<defs><marker id="nd-ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" class="nd-arh"/></marker></defs>`;
  for (const t of ts) for (const p of t.preds || []) { const a = pos.get(p.id), b = pos.get(t.id); if (!a || !b) continue;
    const x1 = a[0] + BW, y1 = a[1] + BH / 2, x2 = b[0], y2 = b[1] + BH / 2, mx = x1 + GX / 2;
    g += `<path d="M${x1} ${y1}H${mx}V${y2}H${x2 - 2}" class="nd-link${V.crit !== false && critOf(t) && critOf(byId.get(p.id)) ? " crit" : ""}" marker-end="url(#nd-ar)"><title>${esc(byId.get(p.id).name)} → ${esc(t.name)} (${p.type}${p.lag ? (p.lag > 0 ? "+" : "") + p.lag : ""})</title></path>`; }
  for (const t of ts) { const [x0, y0] = pos.get(t.id), cr = critOf(t), st = stateOf(t);
    g += `<g class="nd-box${cr ? " crit" : ""}${t.milestone ? " ms" : ""} st-${st}" data-id="${t.id}" tabindex="0" role="button" aria-label="${esc(t.name)}"><rect x="${x0}" y="${y0}" width="${BW}" height="${BH}" rx="${t.milestone ? 14 : 4}"/>
      <text x="${x0 + 8}" y="${y0 + 18}" class="nd-name">${esc(t.name.length > 34 ? t.name.slice(0, 33) + "…" : t.name)}</text>
      <text x="${x0 + 8}" y="${y0 + 38}" class="small">${tr("Mulai")}: ${tgl(t.start)}</text><text x="${x0 + BW - 8}" y="${y0 + 38}" class="small" text-anchor="end">ID: ${esc(t.wbs)}</text>
      <text x="${x0 + 8}" y="${y0 + 56}" class="small">${tr("Akhir")}: ${tgl(t.finish)}</text><text x="${x0 + BW - 8}" y="${y0 + 56}" class="small" text-anchor="end">${tr("Dur")}: ${t.duration ?? 0} ${tr("hr")}</text>
      <text x="${x0 + 8}" y="${y0 + 76}" class="small muted">${esc((t.resource || "").slice(0, 32))}</text><text x="${x0 + BW - 8}" y="${y0 + 76}" class="small" text-anchor="end">${Math.round(t.pct || 0)}%</text><title>${esc(t.name)}</title></g>`; }
  return `<div class="nd"><svg width="${W}" height="${H}" role="img" aria-label="${esc(tr("Diagram jaringan"))} ${esc(S.tl.name)}">${g}</svg></div>`;
}
// Planner Goals: plan outcomes with status, target date and linked tasks (progress = average % of those tasks)
const GOAL_CLS = {"On track": "done", "At risk": "progress", Behind: "late", Done: "done"};
function goals() {
  const gs = S.goals || [], byId = new Map(S.tasks.map((t) => [t.id, t])), ed = canEdit();
  return `<div class="goals">${ed ? `<button type="button" data-goal="new">＋ ${tr("Tambah goal")}</button>` : ""}`
    + (gs.map((g) => `<article class="goal"><div class="row"><h3>${esc(g.name)}</h3><span class="sp"></span><span class="chip st-${GOAL_CLS[g.status] || "planned"}">${esc(g.status || tr("Belum diatur"))}</span>${ed ? `<button type="button" class="link" data-goal="${g.id}">${tr("Ubah")}</button>` : ""}</div>`
      + `${g.notes ? `<div class="small">${richText(g.notes)}</div>` : ""}<div class="small muted">${g.target ? `${tr("Target")} ${tglS(g.target)} · ` : ""}${g.tasks.length} ${tr("tugas")}${g.progress != null ? ` · ${pc(g.progress)}` : ""}</div>`
      + `<div class="gbar"><i data-wpct="${g.progress || 0}"></i></div><ul class="small">${g.tasks.map((i) => byId.get(i)).filter(Boolean).map((t) => `<li><a href="#" data-open="${t.id}">${esc(t.wbs)} ${esc(t.name)}</a> · ${pc(t.pct)}</li>`).join("")}</ul></article>`).join("")
      || `<p class="muted">${tr("Belum ada goal. Goal menjelaskan hasil yang ingin dicapai timeline ini dan tugas yang mendukungnya.")}</p>`) + "</div>";
}
async function loadGoals() { if (!S.tl) return; try { S.goals = await api(`/api/timelines/${S.tl.id}/goals`); render(); } catch { /* shown without goals */ } }
function goalDlg(id) {
  const g = (S.goals || []).find((x) => x.id === id); S.goalEdit = g?.id ?? null;
  $("#go-name").value = g?.name || ""; $("#go-status").value = g?.status || ""; $("#go-target").value = g?.target || ""; $("#go-notes").value = g?.notes || ""; $("#go-msg").textContent = "";
  $("#go-tasks").innerHTML = leaves().map((t) => `<option value="${t.id}"${g?.tasks.includes(t.id) ? " selected" : ""}>${esc(t.wbs)} ${esc(t.name)}</option>`).join("");
  $("#go-del").hidden = !g; $("#d-goal").showModal(); $("#go-name").focus();
}
$("#go-x").addEventListener("click", () => $("#d-goal").close());
$("#go-form").addEventListener("submit", async (e) => {
  e.preventDefault(); const b = {name: $("#go-name").value, status: $("#go-status").value, target: $("#go-target").value || null, notes: $("#go-notes").value, tasks: [...$("#go-tasks").selectedOptions].map((o) => +o.value)};
  try { await api(`/api/timelines/${S.tl.id}/goals${S.goalEdit ? "/" + S.goalEdit : ""}`, b, S.goalEdit ? "PATCH" : "POST"); $("#d-goal").close(); await loadGoals(); } catch (err) { $("#go-msg").textContent = err.message; }
});
$("#go-del").addEventListener("click", async () => { if (!S.goalEdit || !confirm(tr("Hapus goal ini?"))) return; await api(`/api/timelines/${S.tl.id}/goals/${S.goalEdit}`, undefined, "DELETE"); $("#d-goal").close(); await loadGoals(); });
const MODES = {gantt: null, board, calendar, charts, goals, network};
function toToday() { const g = $("#gantt"); g.scrollLeft = Math.max(0, (S.todayX || 0) - (g.clientWidth - (S.leftW || 660)) / 3); }

// ---- task form ------------------------------------------------------------------------------------------------------
const FIELDS = ["name", "resource", "priority", "status", "pct", "start", "finish", "astart", "afinish", "bstart", "bfinish", "cons", "cdate", "deadline", "bcost", "fcost", "acost", "notes", "work"];
function openTask(id, milestone, after) {
  const t = id ? S.tasks.find((x) => x.id === id) : null;
  S.edit = {id: t?.id ?? null, version: t?.version, preds: (t?.preds || []).map((p) => ({...p})), links: linksOf(t?.custom), after: after ?? S.focus};
  $("#t-title").textContent = tr("Informasi Tugas"); $("#t-wbsname").textContent = t ? `${t.wbs} ${t.name}` : tr(milestone ? "Tambah milestone" : "Tambah tugas"); tiTab("gen");
  $("#t-priority").innerHTML = S.tl.priorities.map((p) => `<option value="${esc(p)}">${esc(p || "(tanpa prioritas)")}</option>`).join("");
  $("#t-status").innerHTML = S.tl.statuses.map((p) => `<option value="${esc(p)}">${esc(p || "(otomatis)")}</option>`).join("");
  for (const k of FIELDS) $("#t-" + k).value = t ? (t[k] ?? "") : "";
  if (!t) { $("#t-name").value = ""; $("#t-start").value = S.tl.today; $("#t-pct").value = 0; }
  $("#t-type").value = (t ? t.milestone : milestone) ? "M" : "T"; $("#t-dur").value = t && !t.milestone ? t.duration ?? "" : "";
  const parent = !!t?.parent, ro = !canEdit();
  for (const k of ["start", "finish", "pct", "dur", "type"]) $("#t-" + k).disabled = parent || ro;
  document.querySelectorAll("#d-task input, #d-task select, #d-task textarea").forEach((el) => { if (ro) el.disabled = true; else if (!["t-start", "t-finish", "t-pct", "t-dur", "t-type"].includes(el.id)) el.disabled = false; });
  $("#t-save").hidden = $("#t-del").hidden = $("#t-dup").hidden = $("#t-recur").hidden = $("#t-split").hidden = $("#t-moveto").hidden = ro; $("#t-myday").hidden = !t; if (!t) $("#t-del").hidden = $("#t-dup").hidden = $("#t-recur").hidden = $("#t-split").hidden = $("#t-moveto").hidden = true;
  $("#t-dep-task").innerHTML = `<option value="">-- Pilih predecessor --</option>` + S.tasks.filter((x) => x.id !== t?.id).map((x) => `<option value="${x.id}">${esc(x.wbs)} - ${esc(x.name)}</option>`).join("");
  const cx = t?.custom || {};
  for (const [id, k] of TI_FLAGS) $("#t-" + id).checked = !!cx[k];
  for (const [id, k, d] of TI_VALS) $("#t-" + id).value = cx[k] ?? d;
  { const [u, n] = String(cx._repeat || "").split(":"); $("#t-repeat").value = u || ""; $("#t-repeatn").value = n || 1; }
  $("#t-wbs").value = t?.wbs || ""; $("#t-ms").checked = $("#t-type").value === "M"; $("#t-ms").disabled = $("#t-type").disabled;
  $(t?.cons === "MSO" ? "#t-sm-man" : "#t-sm-auto").checked = true; $("#t-sm-man").disabled = $("#t-sm-auto").disabled = parent || ro; smSync();
  predList(); linkList(); picList(); $("#t-msg").textContent = ""; notesPrev(); fileList().catch(() => {});
  { const by = t && (S.tl.members || []).find((m) => m.id === t.created_by), when = t?.created_at ? tglS(String(t.created_at).slice(0, 10)) : "";
    $("#t-created").textContent = t && (by || when || cx._cby) ? `${tr("Dibuat oleh")} ${by ? by.name || by.username : cx._cby || "?"}${when || cx._cdate ? " · " + (when || tglS(cx._cdate)) : ""}` : ""; }
  const cols = S.tl.custom_cols || [];
  $("#t-custom").innerHTML = cols.length ? `<table class="ti-table"><thead><tr><th>${tr("Nama kolom kustom")}</th><th>${tr("Nilai")}</th></tr></thead><tbody>` + cols.map((c, i) => `<tr><td>${esc(c)}</td><td><input data-col="${esc(c)}" id="t-cx${i}" aria-label="${esc(c)}" value="${esc((t?.custom || {})[c] || "")}"${ro ? " disabled" : ""}></td></tr>`).join("") + "</tbody></table>" : `<p class="muted small">${tr("Belum ada kolom kustom. Tambahkan di Pengaturan > Kolom.")}</p>`;
  const su = t ? succOf(t.id) : []; $("#t-succ").textContent = su.length ? "Penerus (dependents): " + su.map((x) => `${x.wbs} ${x.name}`).join(", ") : "";
  $("#t-ecost").textContent = t && !t.milestone ? money(estCost(t)) : "";
  const who = t && busyBy(t.id); $("#t-busy").hidden = !who; $("#t-busy").textContent = who ? `${who} juga sedang membuka tugas ini. Yang menyimpan kedua akan diminta memuat isi terbaru.` : "";
  S.focus = t?.id ?? null; sendFocus(); S.dirtyDates = false;
  $("#d-task").showModal();
}
// Notes with simple formatting (Planner rich-text notes): **bold**, *italic*, __underline__, "- " bullets, "1. " numbers,
// links. Stored as plain text so it stays readable in exports; rendered here after escaping.
function richText(src) {
  const inl = (x) => esc(x).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/__(.+?)__/g, "<u>$1</u>").replace(/(^|[^*])\*([^*]+)\*/g, "$1<i>$2</i>")
    .replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>');
  let out = "", list = "";
  for (const line of String(src || "").split("\n")) {
    const m = line.match(/^\s*(?:([-*•])|(\d+)[.)])\s+(.*)$/), kind = m ? (m[1] ? "ul" : "ol") : "";
    if (list && kind !== list) { out += `</${list}>`; list = ""; }
    if (kind && !list) { out += `<${kind}>`; list = kind; }
    out += kind ? `<li>${inl(m[3])}</li>` : line.trim() ? `<div>${inl(line)}</div>` : "<br>";
  }
  return out + (list ? `</${list}>` : "");
}
function notesPrev() { $("#t-notes-prev").innerHTML = richText($("#t-notes").value) || `<span class="muted small">${tr("Pratinjau catatan")}</span>`; }
$("#t-notes").addEventListener("input", notesPrev);
$("#t-notes-bar").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]"); if (!b) return; const ta = $("#t-notes"), [a, z] = [ta.selectionStart, ta.selectionEnd], sel = ta.value.slice(a, z), f = b.dataset.fmt;
  const ins = f === "ul" || f === "ol" ? sel.split("\n").map((l, i) => (f === "ul" ? "- " : `${i + 1}. `) + l).join("\n") : f + (sel || tr("teks")) + f;
  ta.setRangeText(ins, a, z, "end"); ta.focus(); notesPrev();
});
const PRED_TYPE = {FS: "Finish-to-Start (FS)", SS: "Start-to-Start (SS)", FF: "Finish-to-Finish (FF)", SF: "Start-to-Finish (SF)"};
function predList() {
  const w = new Map(S.tasks.map((t) => [t.id, t])), ro = !canEdit();
  $("#t-preds").innerHTML = S.edit.preds.map((p, i) => `<tr><td>${esc(w.get(p.id)?.wbs || "?")}</td><td>${esc(w.get(p.id)?.name || "")}</td><td>${PRED_TYPE[p.type] || p.type}</td><td>${p.lag || 0}d</td><td>${ro ? "" : `<button type="button" class="link" data-rm="${i}" aria-label="${tr("Hapus")}">✕</button>`}</td></tr>`).join("");
}
// Task Information extras kept in custom under "_" keys (MS Project fields Milestone does not schedule with)
const TI_FLAGS = [["est", "_est"], ["inactive", "_inactive"], ["ontl", "_ontl"], ["hidebar", "_hidebar"], ["rollup", "_rollup"], ["effort", "_effort"]];
const TI_VALS = [["aowner", "_aowner", ""], ["units", "_units", ""], ["ttype", "_ttype", "FU"], ["cal", "_cal", ""], ["evm", "_evm", "pct"], ["labels", "_labels", ""]];
function smSync() {  // Manually Scheduled: constraint fields are not editable (as in MS Project)
  const man = $("#t-sm-man").checked, ro = !canEdit();
  $("#t-cons").disabled = $("#t-cdate").disabled = man || ro;
  $("#t-advnote").textContent = man ? tr("Sebagian kolom di atas tidak bisa diubah karena tugas dijadwalkan manual.") : "";
}
// Attachments (links only, Planner "Add attachment > Link") in custom._links: one "url name" per line
const linksOf = (cx) => String(cx?._links || "").split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const i = l.indexOf(" "); return i < 0 ? {url: l, name: ""} : {url: l.slice(0, i), name: l.slice(i + 1)}; });
function linkList() {
  const ro = !canEdit();
  $("#t-links").innerHTML = S.edit.links.map((l, i) => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.name || l.url)}</a>${ro ? "" : ` <button type="button" class="link" data-rml="${i}" aria-label="${tr("Hapus")}">✕</button>`}</li>`).join("") || `<li class="muted small">${tr("Belum ada lampiran")}</li>`;
  $("#t-link-add").disabled = $("#t-link-url").disabled = $("#t-link-name").disabled = ro;
}
// Task files (Planner: Attach > File), kept on the server's data folder and downloaded with the original name
const kb = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB");
async function fileList() {
  const id = S.edit?.id, ro = !canEdit(); $("#t-file-l").hidden = ro || !id;
  if (!id) { $("#t-files").innerHTML = `<li class="muted small">${tr("Simpan tugas dulu untuk mengunggah file.")}</li>`; return; }
  const fs = await api(`/api/timelines/${S.tl.id}/tasks/${id}/files`);
  $("#t-files").innerHTML = fs.map((f) => `<li><a href="/api/timelines/${S.tl.id}/tasks/${id}/files/${f.id}" download="${esc(f.name)}">${esc(f.name)}</a> <span class="small muted">${kb(f.size)} · ${esc(f.who || "")}</span>${ro ? "" : ` <button type="button" class="link" data-rmf="${f.id}" aria-label="${tr("Hapus")}">✕</button>`}</li>`).join("") || `<li class="muted small">${tr("Belum ada file")}</li>`;
}
$("#t-file").addEventListener("change", async (e) => {
  for (const f of e.target.files) {
    if (f.size > 10 * 1048576) { toast(`${f.name}: ${tr("lebih dari 10 MB")}`, true); continue; }
    const r = await fetch(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/files?name=${encodeURIComponent(f.name)}`, {method: "POST", headers: {"x-milestone": "1", "content-type": "application/octet-stream"}, body: f});
    if (!r.ok) toast(`${f.name}: ${(await r.json().catch(() => ({}))).error || r.status}`, true);
  }
  e.target.value = ""; fileList();
});
$("#t-files").addEventListener("click", async (e) => { const b = e.target.closest("[data-rmf]"); if (!b || !confirm(tr("Hapus file ini?"))) return; await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/files/${b.dataset.rmf}`, undefined, "DELETE"); fileList(); });
// Task chat (Planner): comments with @mentions
async function chatLoad() {
  const id = S.edit?.id; if (!id) { $("#t-chat").innerHTML = `<li class="muted small">${tr("Simpan tugas dulu untuk mengobrol.")}</li>`; return; }
  const cs = await api(`/api/timelines/${S.tl.id}/tasks/${id}/comments`);
  const mention = (b) => esc(b).replace(/(^|\s)@([\w.-]+)/g, '$1<b class="mention">@$2</b>');
  $("#t-chat").innerHTML = cs.map((c) => `<li><div class="small muted">${esc(c.who || "?")} · ${esc(new Date(c.at).toLocaleString(document.documentElement.lang === "en" ? "en-GB" : "id-ID", {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"}))}${c.user_id === S.me.id ? ` <button type="button" class="link" data-rmc="${c.id}" aria-label="${tr("Hapus")}">✕</button>` : ""}</div><div class="chat-b">${mention(c.body)}</div><div class="rx">${Object.entries(c.reactions || {}).map(([e, us]) => `<button type="button" data-rx="${c.id}" data-e="${e}" class="${us.some((x) => x.id === S.me.id) ? "on" : ""}" title="${esc(us.map((x) => x.name).join(", "))}" aria-label="${e} ${us.length}">${e} ${us.length}</button>`).join("")}<button type="button" class="rx-add" data-rxadd="${c.id}" aria-label="${tr("Beri reaksi")}" title="${tr("Beri reaksi")}">☺+</button></div></li>`).join("") || `<li class="muted small">${tr("Mulai percakapan")}</li>`;
  const ul = $("#t-chat"); ul.scrollTop = ul.scrollHeight;
}
function tiTab(k) {
  if (k === "chat") chatLoad().catch((e) => { $("#t-msg").textContent = e.message; });
  document.querySelectorAll("#d-task [data-ti]").forEach((b) => { b.classList.toggle("on", b.dataset.ti === k); b.setAttribute("aria-selected", b.dataset.ti === k); });
  document.querySelectorAll("#d-task [data-tp]").forEach((p) => { p.hidden = p.dataset.tp !== k; });
}
function formFields() {
  const f = {}, t = S.edit.id ? S.tasks.find((x) => x.id === S.edit.id) : null;
  for (const k of FIELDS) { const el = $("#t-" + k); if (el.disabled) continue; const v = el.value; f[k] = ["pct", "bcost", "fcost", "acost", "work"].includes(k) ? (v === "" ? null : +v) : v || (["start", "finish", "astart", "afinish", "bstart", "bfinish", "cdate"].includes(k) ? null : ""); }
  if (!$("#t-type").disabled) f.milestone = $("#t-type").value === "M";
  if (!$("#t-dur").disabled && $("#t-dur").value && !S.dirtyDates && !f.milestone) f.duration = +$("#t-dur").value;
  f.preds = S.edit.preds;
  if (!$("#t-sm-man").disabled) {
    if ($("#t-sm-man").checked) { f.cons = "MSO"; f.cdate = $("#t-start").value || t?.start || null; }
    else if ((t?.cons || "") === "MSO") { f.cons = null; f.cdate = null; }
  }
  if (canEdit()) { f.custom = {...(t?.custom || {})};
    for (const [id, k] of TI_FLAGS) { if ($("#t-" + id).checked) f.custom[k] = "1"; else delete f.custom[k]; }
    for (const [id, k, d] of TI_VALS) { const v = String($("#t-" + id).value || "").trim(); if (v && v !== d) f.custom[k] = v; else delete f.custom[k]; }
    { const u = $("#t-repeat").value, n = Math.max(1, Math.min(999, +$("#t-repeatn").value || 1)); if (u) f.custom._repeat = n > 1 ? `${u}:${n}` : u; else delete f.custom._repeat; }
    const lk = S.edit.links.map((l) => (l.url + " " + l.name).trim()).join("\n"); if (lk) f.custom._links = lk; else delete f.custom._links; document.querySelectorAll("#t-custom [data-col]").forEach((el) => { if (el.value.trim()) f.custom[el.dataset.col] = el.value.trim(); else delete f.custom[el.dataset.col]; }); }
  if (t) for (const k of Object.keys(f)) if (JSON.stringify(f[k] ?? null) === JSON.stringify(t[k] ?? null) && k !== "duration") delete f[k];  // send only what changed
  if (t && f.duration === t.duration) delete f.duration;
  return f;
}
async function saveTask() {
  const E = S.edit, base = `/api/timelines/${S.tl.id}/tasks`;
  try {
    if (!$("#t-name").value.trim()) throw new Error("Nama tugas wajib diisi");
    const fields = formFields();
    if (E.id) { if (Object.keys(fields).length) await api(`${base}/${E.id}`, {version: E.version, fields}, "PATCH"); }
    else await api(base, {after: E.after, fields});
    closeTask(); await refresh(); toast("Tersimpan");
  } catch (err) {
    if (err.status === 409) { await refresh(); const t = err.data.task; S.edit.version = t.version; $("#t-msg").textContent = err.message + " Periksa lalu simpan lagi bila masih perlu."; for (const k of FIELDS) $("#t-" + k).value = t[k] ?? ""; S.edit.preds = (t.preds || []).map((p) => ({...p})); predList(); }
    else $("#t-msg").textContent = err.message;
  }
}
function closeTask() { $("#d-task").close(); S.focus = null; sendFocus(); }
async function taskAction(kind) {
  const id = S.edit.id;
  try {
    if (kind === "del") { if (!confirm("Hapus tugas ini beserta sub-tugasnya? (tercatat di riwayat)")) return; await api(`/api/timelines/${S.tl.id}/tasks/${id}`, undefined, "DELETE"); }
    else await api(`/api/timelines/${S.tl.id}/tasks/${id}/duplicate`, {});
    closeTask(); await refresh(); toast(kind === "del" ? "Dihapus" : "Diduplikasi");
  } catch (err) { $("#t-msg").textContent = err.message; }
}

async function gridClick(e) {
  if (e.target.closest(".cell-ed")) return;
  const cd = e.target.closest("td[data-c]");
  if (cd) { selectTask(+cd.dataset.id); return cellEdit(cd, +cd.dataset.id, cd.dataset.c); }
  const nb = e.target.closest("button.open");
  if (nb && canEdit() && e.detail === 1) {  // click the name: edit it in the cell; double-click opens Task Information
    const id = +nb.dataset.id; selectTask(id);
    clearTimeout(S.nameT); S.nameT = setTimeout(() => { const n = document.querySelector(`#gantt tr.row-${id} button.open`); if (n) nameEdit(n, id); }, 260); return;
  }
  if (nb && canEdit()) return;
  const b = e.target.closest("button");
  if (!b) { const tr = e.target.closest("tr[class*='row-']"); if (tr) { selectTask(+tr.className.match(/row-(\d+)/)[1]); } return; }
  const id = +b.dataset.id;
  if (b.classList.contains("tog")) { S.fold.has(id) ? S.fold.delete(id) : S.fold.add(id); return render(); }
  if (b.classList.contains("open")) return openTask(id);
  if (b.classList.contains("sorth")) { const k = b.dataset.sort, cur = V.sort || {}; V.sort = cur.key !== k ? {key: k, dir: "asc"} : cur.dir === "asc" ? {key: k, dir: "desc"} : null; localStorage.setItem("ms-view", JSON.stringify(V)); return render(); }
  if (b.classList.contains("dots")) { e.stopPropagation(); return rowMenu(b); }
}
async function gridChange(e) {
  const cb = e.target.closest(".done"); if (!cb) return;
  const t = S.tasks.find((x) => x.id === +cb.dataset.id);
  const fields = cb.checked ? {pct: 100, status: "Completed", astart: t.astart || t.start, afinish: t.afinish || (S.tl.today < t.finish ? S.tl.today : t.finish)} : {pct: 0, status: "", afinish: null};
  try { await api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields}, "PATCH"); await refresh(); }
  catch (err) { toast(err.message, true); cb.checked = !cb.checked; if (err.status === 409) refresh(); }
}

// ---- share, settings, audit, users ----------------------------------------------------------------------------------
function shareTable() {
  $("#s-table").innerHTML = "<tr><th>Akun</th><th>Peran</th><th></th></tr>" + S.tl.members.map((m) => `<tr><td>${esc(m.name || m.username)} <span class="muted small">${esc(m.username)}</span></td><td>${esc(m.role)}</td><td><button type="button" class="link danger" data-rm="${m.id}">Keluarkan</button></td></tr>`).join("");
}
async function share() {
  try { await api(`/api/timelines/${S.tl.id}/members`, {username: $("#s-user").value.trim(), role: $("#s-role").value}, "PUT"); $("#s-user").value = ""; $("#s-msg").textContent = ""; S.tl.members = (await api(`/api/timelines/${S.tl.id}`)).members; shareTable(); }
  catch (err) { $("#s-msg").textContent = err.message; }
}
function setTab(name) {
  document.querySelectorAll("#d-set .set-tabs .tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll("#d-set .pane").forEach((p) => { p.hidden = p.dataset.pane !== name; });
  if (name === "cols") colsTable(); if (name === "proj") projTable();
}
function openSettings(tab) {
  const cal = S.tl.calendar, o = S.tl.opts || {}, own = S.tl.role === "owner"; $("#g-name").value = S.tl.name; $("#g-cur").value = S.tl.currency;
  $("#g-days").innerHTML = [6, 0, 1, 2, 3, 4, 5].map((i) => `<label class="inline"><input type="checkbox" value="${i}"${cal.days.includes(i) ? " checked" : ""}> ${["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"][i]}</label>`).join("");
  $("#g-hol").value = cal.holidays.join("\n"); $("#g-msg").textContent = "";
  $("#g-lead").value = S.tl.lead || ""; $("#g-budget").value = S.tl.budget ?? ""; $("#g-sd").value = S.tl.status_date || ""; $("#g-theme").value = S.tl.theme || ""; $("#g-tpl").checked = !!S.tl.template; $("#g-lang").value = LANG(); $("#g-ws").value = S.tl.workhours?.start || "09:00"; $("#g-we").value = S.tl.workhours?.end || "18:00";
  $("#g-res").value = (S.tl.resources || []).map((r) => [r.name, r.rate, r.dept, (r.days || []).map((d) => RDAYS[d]).join(","), (r.off || []).join(" "), r.max && r.max !== 100 ? r.max + "%" : ""].join(" ; ").replace(/( ; )+$/, "")).join("\n"); $("#g-cols").value = (S.tl.custom_cols || []).join("\n");
  $("#g-costs").checked = o.costs !== false; $("#g-autocost").checked = o.auto_cost !== false;
  document.querySelectorAll('[name="g-pct"]').forEach((r) => { r.checked = r.value === (o.pct_mode || "weighted"); });
  document.querySelectorAll('[name="g-pdur"]').forEach((r) => { r.checked = r.value === (o.parent_dur || "span"); });
  document.querySelectorAll('#d-set [data-pane="gen"] input, #d-set [data-pane="gen"] textarea, #d-set [data-pane="gen"] select').forEach((el) => { el.disabled = !own; });
  $("#g-save").hidden = $("#g-archive").hidden = !own; $("#g-ro").hidden = own;
  viewForm(); setTab(tab || "disp"); if (!$("#d-set").open) $("#d-set").showModal();
}
async function saveSettings() {
  try {
    await api(`/api/timelines/${S.tl.id}`, {name: $("#g-name").value, currency: $("#g-cur").value,
      calendar: {days: [...document.querySelectorAll("#g-days input:checked")].map((x) => +x.value), holidays: $("#g-hol").value.split(/[\s,;]+/).filter(Boolean)},
      lead: $("#g-lead").value, budget: $("#g-budget").value === "" ? null : +$("#g-budget").value, workhours: {start: $("#g-ws").value, end: $("#g-we").value}, status_date: $("#g-sd").value || "", theme: $("#g-theme").value, template: $("#g-tpl").checked,
      resources: $("#g-res").value.split("\n").map((l) => l.split(";").map((x) => x.trim())).filter((a) => a[0]).map(([name, rate, dept, days, off, max]) => ({name, max: +String(max || "").replace(/[^\d.]/g, "") || 100, rate: +String(rate || 0).replace(/[^\d.]/g, "") || 0, dept: dept || "",
        days: (days || "").split(/[,\s]+/).map((d) => RDAYS.findIndex((x) => x.toLowerCase() === d.slice(0, 3).toLowerCase())).filter((i) => i >= 0), off: (off || "").split(/[,\s]+/).filter(Boolean)})),
      custom_cols: $("#g-cols").value.split("\n").map((x) => x.trim()).filter(Boolean),
      opts: {costs: $("#g-costs").checked, auto_cost: $("#g-autocost").checked, pct_mode: document.querySelector('[name="g-pct"]:checked')?.value, parent_dur: document.querySelector('[name="g-pdur"]:checked')?.value}}, "PATCH");
    S.tl.theme = $("#g-theme").value; S.tl.template = $("#g-tpl").checked; $("#v-tl").dataset.theme = S.tl.theme;
    await refresh(); $("#g-msg").textContent = ""; toast("Pengaturan disimpan");
  } catch (err) { $("#g-msg").textContent = err.message; }
}
function colsTable() {
  const all = [...Object.keys(COLDEF), ...(S.tl.custom_cols || []).map((c) => "c:" + c)].filter((c) => colDef(c));
  const order = [...V.cols.filter((c) => all.includes(c)), ...all.filter((c) => !V.cols.includes(c))];
  $("#c-table").innerHTML = "<tr><th>Kolom</th><th>Jenis</th><th>Tampil</th><th>Urutan</th></tr>" + order.map((c, i) => `<tr><td>${esc(colDef(c)[0])}</td><td>${c.startsWith("c:") ? "Kustom" : "Sistem"}</td>`
    + `<td><label class="inline"><input type="checkbox" data-col="${esc(c)}"${V.cols.includes(c) ? " checked" : ""}> ${V.cols.includes(c) ? "Tampil" : "Sembunyi"}</label></td>`
    + `<td><button type="button" class="link" data-mv="${i}" data-d="-1" aria-label="Naik"${i ? "" : " disabled"}>↑</button> <button type="button" class="link" data-mv="${i}" data-d="1" aria-label="Turun"${i < order.length - 1 ? "" : " disabled"}>↓</button></td></tr>`).join("");
  S.colOrder = order;
}
function colsSave() {
  const on = new Set([...document.querySelectorAll("#c-table [data-col]:checked")].map((x) => x.dataset.col));
  V.cols = S.colOrder.filter((c) => on.has(c)); localStorage.setItem("ms-view", JSON.stringify(V)); colsTable(); render();
}
async function projTable() {
  const d = await api("/api/timelines");
  $("#p-table").innerHTML = "<tr><th>No</th><th>Proyek</th><th>Lead</th><th>Tugas</th><th>Peran</th><th></th></tr>" + d.timelines.map((t, i) => `<tr><td>${i + 1}</td><td><a href="#/t/${t.id}">${esc(t.name)}</a></td><td>${esc(t.lead || "")}</td><td class="n">${t.summary.tasks}</td><td>${esc(t.role)}</td>`
    + `<td><button type="button" class="link" data-copy="${t.id}">Duplikasi</button>${t.role === "owner" ? ` <button type="button" class="link danger" data-arch="${t.id}" data-n="${esc(t.name)}">Arsipkan</button>` : ""}</td></tr>`).join("");
}
async function openAudit() {
  const rows = await api(`/api/timelines/${S.tl.id}/audit`), names = new Map(S.tasks.map((t) => [t.id, `${t.wbs} ${t.name}`]));
  const act = {add: "tambah tugas", edit: "ubah tugas", move: "pindah", delete: "hapus", duplicate: "duplikasi", settings: "pengaturan", share: "bagikan", unshare: "keluarkan anggota", new: "buat timeline", import: "impor", archive: "arsipkan"};
  $("#a-table").innerHTML = "<tr><th>Waktu</th><th>Oleh</th><th>Aksi</th><th>Tugas</th></tr>" + rows.map((r) => `<tr><td>${esc(r.at.slice(0, 16).replace("T", " "))}</td><td>${esc(r.who)}</td><td>${esc(act[r.action] || r.action)}${r.detail?.fields ? ` <span class="muted small">${esc(r.detail.fields.join(", "))}</span>` : ""}</td><td>${esc(names.get(r.task_id) || (r.task_id ? "(dihapus)" : ""))}</td></tr>`).join("");
  $("#d-audit").showModal();
}
async function openUsers() {
  show("users"); $("#crumb").textContent = "› Akun";
  const rs = await api(`/api/users?q=${encodeURIComponent($("#u-q").value)}`);
  $("#u-table").innerHTML = "<tr><th>Username</th><th>Nama</th><th>Email</th><th>Admin</th><th>Status</th><th></th></tr>" + rs.map((u) => `<tr><td>${esc(u.username)}</td><td>${esc(u.name)}</td><td>${esc(u.email || "")} <button type="button" class="link" data-mail="${u.id}" data-v="${esc(u.email || "")}">ubah</button></td><td>${u.is_admin ? "ya" : ""}</td><td>${u.active ? "aktif" : "nonaktif"}</td>`
    + `<td><button type="button" class="link" data-act="${u.id}" data-on="${u.active ? 0 : 1}">${u.active ? "Nonaktifkan" : "Aktifkan"}</button> <button type="button" class="link" data-pw="${u.id}">Reset password</button></td></tr>`).join("");
}

// ---- wiring ---------------------------------------------------------------------------------------------------------
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { await api("/api/login", {username: $("#l-user").value, password: $("#l-pw").value}); $("#l-pw").value = ""; route(); }
  catch (err) { $("#l-msg").textContent = err.message; }
});
$("#logout").addEventListener("click", async () => { await api("/api/logout", {}); closeWs(); show("login"); });
$("#pw-btn").addEventListener("click", async () => {
  const old = prompt("Password lama"); if (!old) return; const nw = prompt("Password baru (min 8)"); if (!nw) return;
  try { await api("/api/me/password", {old, new: nw}); toast("Password diganti. Silakan login ulang."); show("login"); } catch (err) { toast(err.message, true); }
});
$("#users-btn").addEventListener("click", () => { location.hash = "#/users"; });
$("#users-back").addEventListener("click", () => { location.hash = "#/"; });
$("#u-q").addEventListener("input", openUsers);
$("#u-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { await api("/api/users", {username: $("#u-name").value, name: $("#u-full").value, email: $("#u-mail").value, password: $("#u-pw").value, is_admin: $("#u-admin").checked}); e.target.reset(); $("#u-msg").textContent = ""; toast("Akun dibuat"); openUsers(); }
  catch (err) { $("#u-msg").textContent = err.message; }
});
$("#u-table").addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  try {
    if (b.dataset.act) await api(`/api/users/${b.dataset.act}`, {active: b.dataset.on === "1"}, "PATCH");
    if (b.dataset.mail) { const v = prompt("Email untuk pengingat (kosongkan untuk menghapus)", b.dataset.v); if (v === null) return; await api(`/api/users/${b.dataset.mail}`, {email: v}, "PATCH"); toast("Email disimpan"); }
    if (b.dataset.pw) { const pw = prompt("Password baru (min 8)"); if (!pw) return; await api(`/api/users/${b.dataset.pw}`, {password: pw}, "PATCH"); toast("Password direset"); }
    openUsers();
  } catch (err) { toast(err.message, true); }
});
$("#side-tog").addEventListener("click", () => { const mini = !$("#side").classList.contains("mini"); localStorage.setItem("ms-side", mini ? "mini" : ""); $("#side").classList.toggle("mini", mini); $("#side-tog").setAttribute("aria-expanded", !mini); });
$("#side-new").addEventListener("click", () => $("#new-tl").click());
$("#plan-tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-pf]"); if (b) { S.planFilter = b.dataset.pf; planTable(); } });
$("#plan-q").addEventListener("input", () => planTable());
$("#my-table").addEventListener("click", (e) => { const a = e.target.closest("a[data-task]"); if (a) S.openAfter = +a.dataset.task; });
// PIC suggestions: timeline members (username and name), so "Tugas saya" finds the task (Planner assigns people, not text)
function picList() {
  const o = new Set(); (S.tl?.members || []).forEach((m) => { if (m.username) o.add(m.username); if (m.name) o.add(m.name); });
  (S.tl?.resources || []).forEach((r) => r.name && o.add(r.name));
  $("#pic-list").innerHTML = [...o].map((x) => `<option value="${esc(x)}">`).join("");
}
$("#plan-table").addEventListener("click", (e) => { const b = e.target.closest("[data-pin]"); if (b) pinToggle(+b.dataset.pin); });
$("#pin-btn").addEventListener("click", () => S.tl && pinToggle(S.tl.id));
// New timeline: blank or from a template (Planner: Create a plan > templates)
$("#new-tl").addEventListener("click", async () => {
  $("#n-name").value = ""; $("#n-start").value = new Date().toISOString().slice(0, 10); $("#n-note").textContent = "";
  let tpls = []; try { tpls = await api("/api/templates"); } catch { /* blank only */ }
  $("#n-tpl").innerHTML = `<option value="">${tr("Timeline kosong")}</option>` + tpls.map((t) => `<option value="${t.id}">${esc(t.name)} (${t.tasks} ${tr("tugas")})</option>`).join("");
  $("#n-startl").hidden = true; $("#d-new").showModal(); $("#n-name").focus();
});
$("#n-tpl").addEventListener("change", () => { $("#n-startl").hidden = !$("#n-tpl").value; if ($("#n-tpl").value && !$("#n-name").value) $("#n-name").value = $("#n-tpl").selectedOptions[0].textContent.replace(/ \(\d+ .*\)$/, ""); });
$("#n-x").addEventListener("click", () => $("#d-new").close());
$("#n-form").addEventListener("submit", async (e) => {
  e.preventDefault(); const name = $("#n-name").value.trim(); if (!name) return;
  try {
    const tpl = $("#n-tpl").value, r = tpl ? await api(`/api/templates/${tpl}/use`, {name, start: $("#n-start").value}) : await api("/api/timelines", {name});
    $("#d-new").close(); location.hash = `#/t/${r.id ?? r.timelines[0]}`;
  } catch (err) { $("#n-note").textContent = err.message; }
});
// Planner Settings > Notifications
$("#notif-btn").addEventListener("click", async () => { const p = await api("/api/me/prefs"); for (const k of ["assign", "mention", "digest"]) $("#nf-" + k).checked = p[k]; $("#d-notif").showModal(); });
$("#nf-x").addEventListener("click", () => $("#d-notif").close());
$("#nf-save").addEventListener("click", async () => { try { await api("/api/me/prefs", {assign: $("#nf-assign").checked, mention: $("#nf-mention").checked, digest: $("#nf-digest").checked}, "PUT"); $("#d-notif").close(); toast(tr("Pengaturan notifikasi disimpan")); } catch (err) { toast(err.message, true); } });
$("#help-btn").addEventListener("click", () => { $("#h-ver").textContent = `${tr("Masuk sebagai")} ${S.me?.name || S.me?.username || ""}`; $("#d-help").showModal(); });
$("#h-x").addEventListener("click", () => $("#d-help").close());
$("#import").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try {
    let r;
    if (/\.(xml|xlsx)$/i.test(f.name)) {  // Microsoft Project XML or Microsoft Planner Excel export
      const xl = /\.xlsx$/i.test(f.name), res = await fetch(xl ? "/api/import/planner" : "/api/import/msproject", {method: "POST", headers: {"x-milestone": "1", "content-type": xl ? "application/octet-stream" : "application/xml"}, body: await f.arrayBuffer()});
      r = await res.json().catch(() => ({})); if (!res.ok) throw new Error(r.error || `Gagal (${res.status})`);
    } else r = await api("/api/import", JSON.parse(await f.text())); toast(`${r.timelines.length} timeline diimpor`); openList(); } catch (err) { toast(err.message, true); }
});
$("#back").addEventListener("click", () => { location.hash = "#/"; });
$("#state").addEventListener("change", render);
$("#label").addEventListener("change", () => { V.label = $("#label").value; localStorage.setItem("ms-view", JSON.stringify(V)); render(); });
$("#scale").addEventListener("change", () => { render(); toToday(); });
$("#q").addEventListener("input", render);
$("#today").addEventListener("click", toToday);
$("#expand").addEventListener("click", () => { S.fold.clear(); render(); });
$("#collapse").addEventListener("click", () => { S.tasks.filter((t) => t.parent).forEach((t) => S.fold.add(t.id)); render(); });
$("#gantt").addEventListener("click", gridClick);
$("#gantt").addEventListener("click", (e) => { const g = e.target.closest("[data-goal]"); if (g) { goalDlg(g.dataset.goal === "new" ? null : +g.dataset.goal); return; }
  const o = e.target.closest(".goal [data-open]"); if (o) { e.preventDefault(); selectTask(+o.dataset.open); openTask(+o.dataset.open); } });
$("#modes").addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (!b) return; V.mode = b.dataset.mode; localStorage.setItem("ms-view", JSON.stringify(V)); render(); });
$("#bgroup").value = V.bgroup || "bucket";
$("#bgroup").addEventListener("change", () => { V.bgroup = $("#bgroup").value; localStorage.setItem("ms-view", JSON.stringify(V)); render(); });
$("#gantt").addEventListener("click", (e) => {
  const c = e.target.closest("[data-cal]"); if (c) { const k = c.dataset.cal, d = new Date((S.calDay || S.tl.today) + "T00:00:00Z");
    if (V.calweek) d.setUTCDate(d.getUTCDate() + 7 * (+k || 0)); else { d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + (+k || 0)); }
    S.calDay = k === "today" ? null : d.toISOString().slice(0, 10); return render(); }
  const cm = e.target.closest("[data-calmode]"); if (cm) { V.calweek = cm.dataset.calmode === "week"; localStorage.setItem("ms-view", JSON.stringify(V)); return render(); }
  const cf = e.target.closest("[data-calfuture]"); if (cf) { V.calfuture = cf.checked; localStorage.setItem("ms-view", JSON.stringify(V)); return render(); }
  const ab = e.target.closest("[data-addbucket]"), at = e.target.closest("[data-addtask]");
  if (ab || at) {  // Planner: "Add a new bucket" / "Add task" in a bucket
    const name = prompt(ab ? tr("Nama bucket baru") : tr("Nama tugas baru")); if (!name || !name.trim()) return;
    const after = ab ? S.tasks.filter((t) => t.level === 0).at(-1)?.id : +at.dataset.addtask || undefined;
    const body = ab ? {after, level: 0, fields: {name: name.trim(), custom: {_bucket: "1"}}} : {after, level: after ? 1 : 0, fields: at.dataset.nodate ? {name: name.trim()} : {name: name.trim(), start: S.tl.today, finish: S.tl.today}};
    api(`/api/timelines/${S.tl.id}/tasks`, body).then(refresh, (err) => toast(err.message, true)); return;
  }
  const dn = e.target.closest("[data-done]");
  if (dn && canEdit()) { const t = S.tasks.find((x) => x.id === +dn.dataset.done); if (t) { const done = stateOf(t) === "done";
    api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields: done ? {pct: 0, status: "", afinish: null} : {pct: 100, astart: t.astart || t.start, afinish: t.afinish || S.tl.today}}, "PATCH").then(refresh, (err) => toast(err.message, true)); } return; }
  const rn = e.target.closest(".bcard [data-rename], .bname");
  if (rn && canEdit()) { boardRename(rn, +rn.dataset.rename); return; }
  const bm = e.target.closest("[data-bmenu]"); if (bm) { bucketMenu(bm, +bm.dataset.bmenu); return; }
  const card = e.target.closest(".bcard"); if (card && !e.target.closest("button")) openTask(+card.dataset.id);
  const nb = e.target.closest(".nd-box"); if (nb) openTask(+nb.dataset.id);
});
// Planner: the card title and the bucket title are edited in place (Enter saves, Esc cancels)
function boardRename(el, id) {
  const t = S.tasks.find((x) => x.id === id); if (!t) return;
  const inp = document.createElement("input"); inp.className = "b-ren"; inp.value = t.name; inp.setAttribute("aria-label", tr("Ganti nama"));
  el.replaceWith(inp); S.cell = {id, c: "name"}; inp.focus(); inp.select();
  let done = false; const end = async (save) => { if (done) return; done = true; S.cell = null; const v = inp.value.trim();
    if (save && v && v !== t.name) { try { await api(`/api/timelines/${S.tl.id}/tasks/${id}`, {version: t.version, fields: {name: v}}, "PATCH"); } catch (err) { toast(err.message, true); } }
    await refresh(); };
  inp.addEventListener("keydown", (ev) => { ev.stopPropagation(); if (ev.key === "Enter") end(true); else if (ev.key === "Escape") end(false); });
  inp.addEventListener("blur", () => end(true));
}
// Planner bucket menu: Rename, Delete, Move left, Move right
function bucketMenu(btn, id) {
  document.querySelector(".bmenu-pop")?.remove();
  const keys = [...document.querySelectorAll(".bcol[data-val]")].map((c) => c.dataset.val), i = keys.indexOf(String(id));
  const m = document.createElement("div"); m.className = "bmenu-pop"; m.setAttribute("role", "menu");
  m.innerHTML = [["ren", "Ganti nama"], ["del", "Hapus"], i > 0 && +keys[i - 1] ? ["up", "Pindah ke kiri"] : null, i < keys.length - 1 && +keys[i + 1] ? ["down", "Pindah ke kanan"] : null]
    .filter(Boolean).map(([k, l]) => `<button type="button" role="menuitem" data-bm="${k}">${tr(l)}</button>`).join("");
  btn.after(m); m.querySelector("button")?.focus();
  const close = () => { m.remove(); document.removeEventListener("click", out, true); };
  const out = (ev) => { if (!m.contains(ev.target)) close(); }; setTimeout(() => document.addEventListener("click", out, true));
  m.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { close(); btn.focus(); } });
  m.addEventListener("click", async (ev) => { const k = ev.target.closest("[data-bm]")?.dataset.bm; if (!k) return; ev.stopPropagation(); close();
    if (k === "ren") return boardRename(document.querySelector(`.bname[data-rename="${id}"]`), id);
    try {
      if (k === "del") { if (!confirm(tr("Hapus bucket ini beserta semua tugasnya? (tercatat di riwayat)"))) return; await api(`/api/timelines/${S.tl.id}/tasks/${id}`, undefined, "DELETE"); }
      else await api(`/api/timelines/${S.tl.id}/tasks/${id}/move`, {op: k});
      await refresh();
    } catch (err) { toast(err.message, true); } });
}
// Board keyboard (Planner): Up/Down between cards, Left/Right between columns, Enter/Space opens, Ctrl+Up/Down moves the task
$("#gantt").addEventListener("keydown", async (e) => {
  const nb = e.target.closest?.(".nd-box"); if (nb && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); return openTask(+nb.dataset.id); }
  const card = e.target.closest?.(".bcard"); if (!card || e.target !== card) return;
  const col = card.closest(".bcol"), list = [...col.querySelectorAll(".bcard")], i = list.indexOf(card);
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); return openTask(+card.dataset.id); }
  if ((e.ctrlKey || e.metaKey) && ["ArrowUp", "ArrowDown"].includes(e.key) && canEdit()) {
    e.preventDefault(); const id = +card.dataset.id;
    try { await api(`/api/timelines/${S.tl.id}/tasks/${id}/move`, {op: e.key === "ArrowUp" ? "up" : "down"}); await refresh(); document.querySelector(`.bcard[data-id="${id}"]`)?.focus(); } catch (err) { toast(err.message, true); }
    return;
  }
  let to = null;
  if (e.key === "ArrowDown") to = list[i + 1]; else if (e.key === "ArrowUp") to = list[i - 1];
  else if (e.key === "ArrowRight" || e.key === "ArrowLeft") { const cols = [...document.querySelectorAll(".bcol")], c2 = cols[cols.indexOf(col) + (e.key === "ArrowRight" ? 1 : -1)]; to = c2?.querySelectorAll(".bcard")[Math.min(i, c2.querySelectorAll(".bcard").length - 1)]; }
  if (to) { e.preventDefault(); to.focus(); to.scrollIntoView({block: "nearest", inline: "nearest"}); }
});
// Board drag and drop: move a card to another status or priority column (as in Planner)
$("#gantt").addEventListener("dragstart", (e) => { const c = e.target.closest?.(".bcard"); if (c) { e.dataTransfer.setData("text/plain", c.dataset.id); c.classList.add("dragging"); } });
$("#gantt").addEventListener("dragend", (e) => e.target.closest?.(".bcard")?.classList.remove("dragging"));
$("#gantt").addEventListener("dragover", (e) => { const col = e.target.closest?.(".bcol"); if (col && ["state", "priority"].includes(V.bgroup)) { e.preventDefault(); col.classList.add("over"); } });
$("#gantt").addEventListener("dragleave", (e) => e.target.closest?.(".bcol")?.classList.remove("over"));
$("#gantt").addEventListener("drop", async (e) => {
  const col = e.target.closest?.(".bcol"); if (!col) return; e.preventDefault(); col.classList.remove("over");
  const t = S.tasks.find((x) => x.id === +e.dataTransfer.getData("text/plain")), v = col.dataset.val; if (!t || !canEdit()) return;
  let fields = null;
  if (V.bgroup === "priority" && t.priority !== v) fields = {priority: v};
  if (V.bgroup === "state" && stateOf(t) !== v) {
    if (v === "done") fields = {pct: 100, astart: t.astart || t.start, afinish: t.afinish || (S.tl.today < t.finish ? S.tl.today : t.finish)};
    else if (v === "planned") fields = {pct: 0, astart: null, afinish: null};
    else if (v === "progress") fields = {pct: (t.pct || 0) > 0 && t.pct < 100 ? t.pct : 10, astart: t.astart || t.start, afinish: null};
    else return toast(tr("Status Terlambat mengikuti tanggal; ubah Finish atau %"), true);
  }
  if (!fields) return;
  try { await api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields}, "PATCH"); await refresh(); } catch (err) { toast(err.message, true); if (err.status === 409) refresh(); }
});
// keyboard shortcuts as in MS Project (docs/GLOSSARY.md)
document.addEventListener("keydown", async (e) => {
  if (!S.tl || $("#v-tl").hidden || document.querySelector("dialog[open]") || e.target.closest?.("input, textarea, select, [contenteditable]")) return;
  const mod = e.ctrlKey || e.metaKey, k = e.key, base = `/api/timelines/${S.tl.id}/tasks`;
  if (mod && !e.shiftKey && k.toLowerCase() === "z") { e.preventDefault(); return canEdit() && undoStep(false); }
  if (mod && (k.toLowerCase() === "y" || (e.shiftKey && k.toLowerCase() === "z"))) { e.preventDefault(); return canEdit() && undoStep(true); }
  if (mod && k.toLowerCase() === "f") { e.preventDefault(); return $("#q").focus(); }
  const list = arrange(visible()).filter((t) => !t.grp), i = list.findIndex((t) => t.id === S.sel), t = list[i];
  if (e.altKey && e.shiftKey && t && canEdit()) {
    const op = {ArrowRight: "in", ArrowLeft: "out", ArrowUp: "up", ArrowDown: "down"}[k];
    if (op) { e.preventDefault(); try { await api(`${base}/${t.id}/move`, {op}); await refresh(); } catch (err) { toast(err.message, true); } }
    return;
  }
  if (!e.altKey && !mod && (k === "ArrowDown" || k === "ArrowUp") && list.length) {
    e.preventDefault(); const n = list[Math.max(0, Math.min(list.length - 1, i < 0 ? 0 : i + (k === "ArrowDown" ? 1 : -1)))]; selectTask(n.id);
    document.querySelector(`#gantt tr.row-${n.id}`)?.scrollIntoView({block: "nearest"}); return;
  }
  if (!t) return;
  if (k === "Enter" || (k === "F2" && e.shiftKey)) { e.preventDefault(); return openTask(t.id); }
  if (mod && e.shiftKey && k === "F5") { e.preventDefault(); const g = $("#gantt"); g.scrollLeft = Math.max(0, ((ms(t.start) - S.lo) / 864e5) * S.ppd - 40); return; }
  if (!canEdit()) return;
  if (k === "Insert") { e.preventDefault(); return openTask(null, false, t.id); }
  if (k === "Delete") {
    e.preventDefault(); if (!confirm(`Hapus "${t.name}" beserta sub-tugasnya? Hapus tidak bisa di-undo (tercatat di Riwayat).`)) return;
    try { await api(`${base}/${t.id}`, undefined, "DELETE"); S.sel = null; await refresh(); toast("Dihapus"); } catch (err) { toast(err.message, true); }
  }
});
$("#undo-btn").addEventListener("click", () => undoStep(false));
$("#redo-btn").addEventListener("click", () => undoStep(true));
$("#baseline-btn").addEventListener("click", async () => {
  if (!confirm("Set Baseline untuk semua tugas? Baseline lama (start, finish, biaya) diganti dengan jadwal sekarang.")) return;
  try { const r = await api(`/api/timelines/${S.tl.id}/baseline`, {}); await refresh(); toast(`Baseline disimpan (${r.count} tugas)`); } catch (err) { toast(err.message, true); }
});
// ---- drag bars like Microsoft Project (docs/GLOSSARY.md): middle = move task (keeps duration, snaps to working days;
// a linked task gets a "Start No Earlier Than" constraint), right edge = change finish (duration), left edge = % Complete
const isoOf = (msv) => new Date(msv).toISOString().slice(0, 10);
const zoneOf = (el, ev) => { if (el.classList.contains("ms")) return "move"; const r = el.getBoundingClientRect(), dx = ev.clientX - r.left; return dx <= 6 ? "pct" : r.right - ev.clientX <= 6 ? "finish" : "move"; };
const CUR = {move: "move", finish: "ew-resize", pct: "pointer"};
let DRAG = null;
$("#gantt").addEventListener("pointermove", (ev) => {
  const el = ev.target.closest?.(".drag");
  if (!DRAG) { if (el && canEdit()) el.style.cursor = CUR[zoneOf(el, ev)]; return; }
  const d = DRAG, dx = ev.clientX - d.x0, days = Math.round(dx / S.ppd), tip = $("#drag-tip");
  if (Math.abs(dx) > 3) d.moved = true; if (!d.moved) return;
  const t = d.t, el2 = d.el;
  if (d.zone === "move" && Math.abs(ev.clientY - d.y0) > RH * 0.8) d.zone = "link";  // MS Project: drag up/down onto another bar = link
  if (d.zone === "link") {
    el2.removeAttribute("transform"); const svg = el2.ownerSVGElement, pt = svg.getBoundingClientRect();
    let ln = svg.querySelector(".linkline"); if (!ln) { ln = document.createElementNS("http://www.w3.org/2000/svg", "line"); ln.setAttribute("class", "linkline"); svg.appendChild(ln); }
    const b = el2.getBoundingClientRect(); ln.setAttribute("x1", b.left + b.width / 2 - pt.left); ln.setAttribute("y1", b.top + b.height / 2 - pt.top); ln.setAttribute("x2", ev.clientX - pt.left); ln.setAttribute("y2", ev.clientY - pt.top);
    const tg = document.elementFromPoint(ev.clientX, ev.clientY)?.closest?.(".drag"), to = tg && +tg.dataset.id !== t.id ? S.tasks.find((x) => x.id === +tg.dataset.id) : null;
    d.to = to; tip.textContent = to ? `Tautkan: ${t.wbs} → ${to.wbs} ${to.name} (Finish-to-Start)` : "Lepas di atas bar tugas lain untuk menautkan";
  }
  if (d.zone === "move") { el2.setAttribute("transform", `translate(${days * S.ppd} 0)`); d.start = isoOf(ms(t.start) + days * DAY); d.finish = isoOf(ms(t.finish) + days * DAY); tip.textContent = `Mulai ${tgl(d.start)} · Selesai ${tgl(d.finish)}`; }
  if (d.zone === "finish") { const f = Math.max(ms(t.start), ms(t.finish) + days * DAY); el2.setAttribute("width", Math.max(4, (f - ms(t.start)) / DAY * S.ppd + S.ppd)); d.finish = isoOf(f); tip.textContent = `Selesai ${tgl(d.finish)}`; }
  if (d.zone === "pct") { const w = +el2.getAttribute("width"); d.pct = Math.max(0, Math.min(100, Math.round((ev.clientX - el2.getBoundingClientRect().left) / w * 100 / 5) * 5)); tip.textContent = `% Complete ${d.pct}%`; }
  tip.hidden = false; tip.style.left = ev.pageX + 12 + "px"; tip.style.top = ev.pageY + 14 + "px";
});
function nameEdit(btn, id) {
  const sp = document.createElement("span"); sp.className = "nm-ed"; btn.replaceWith(sp); cellEdit(sp, id, "name");
}
$("#gantt").addEventListener("dblclick", (ev) => {
  const row = ev.target.closest?.("tr[class*='row-']");
  if (row && !ev.target.closest(".tog, .dots")) { clearTimeout(S.nameT); const id = +row.className.match(/row-(\d+)/)[1]; if (S.cell) { S.cell = null; render(); } return openTask(id); } const el = ev.target.closest?.(".drag, .plan, .act"); if (el?.dataset.id) openTask(+el.dataset.id); });
$("#gantt").addEventListener("pointerdown", (ev) => {
  const el = ev.target.closest?.(".drag"); if (!el || !canEdit() || ev.button !== 0) return;
  const t = S.tasks.find((x) => x.id === +el.dataset.id); if (!t?.start) return;
  DRAG = {el, t, zone: zoneOf(el, ev), x0: ev.clientX, y0: ev.clientY, moved: false}; el.setPointerCapture(ev.pointerId); ev.preventDefault();
});
$("#gantt").addEventListener("pointerup", async () => {
  const d = DRAG; DRAG = null; $("#drag-tip").hidden = true; if (!d) return;
  if (!d.moved) return;
  d.el.ownerSVGElement?.querySelector(".linkline")?.remove();
  if (d.zone === "link") {
    const to = d.to; if (!to) return render();
    if ((to.preds || []).some((p) => p.id === d.t.id)) { toast("Link ini sudah ada"); return render(); }
    try { await api(`/api/timelines/${S.tl.id}/tasks/${to.id}`, {version: to.version, fields: {preds: [...(to.preds || []), {id: d.t.id, type: "FS", lag: 0}]}}, "PATCH"); await refresh(); toast(`Link ${d.t.wbs} → ${to.wbs} dibuat`); }
    catch (err) { toast(err.message, true); render(); }
    return;
  }
  const t = d.t, fields = d.zone === "move" ? {start: d.start, duration: t.milestone ? undefined : t.duration} : d.zone === "finish" ? {finish: d.finish} : {pct: d.pct};
  if (d.zone === "move" && (t.preds || []).length) Object.assign(fields, {cons: "SNET", cdate: d.start});
  if (d.zone === "move" && t.start === d.start) return render();
  try { await api(`/api/timelines/${S.tl.id}/tasks/${t.id}`, {version: t.version, fields}, "PATCH"); await refresh(); toast("Tugas diperbarui"); }
  catch (err) { toast(err.message, true); render(); }
});
$("#gantt").addEventListener("change", gridChange);
$("#add").addEventListener("click", () => openTask(null, false));
$("#addm").addEventListener("click", () => openTask(null, true));
$("#t-save").addEventListener("click", saveTask);
$("#t-cancel").addEventListener("click", closeTask);
$("#t-x").addEventListener("click", closeTask);
$("#t-link-add").addEventListener("click", () => {
  const url = $("#t-link-url").value.trim(); if (!/^https?:\/\/\S+$/i.test(url)) { $("#t-msg").textContent = tr("Tautan harus diawali http:// atau https://"); return; }
  S.edit.links.push({url, name: $("#t-link-name").value.trim().replace(/\s+/g, " ")}); $("#t-link-url").value = $("#t-link-name").value = ""; $("#t-msg").textContent = ""; linkList();
});
$("#t-links").addEventListener("click", (e) => { const b = e.target.closest("[data-rml]"); if (b) { S.edit.links.splice(+b.dataset.rml, 1); linkList(); } });
$("#t-chat-send").addEventListener("click", async () => {
  const body = $("#t-chat-in").value.trim(); if (!body || !S.edit?.id) return;
  try { const r = await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/comments`, {body}); $("#t-chat-in").value = ""; await chatLoad(); if (r.mailed) toast(`${tr("Email dikirim ke")} ${r.mailed} ${tr("orang yang disebut")}`); } catch (err) { $("#t-msg").textContent = err.message; }
});
$("#t-chat-in").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#t-chat-send").click(); } });
const REACT = ["👍", "❤️", "😆", "😮", "😢", "😡"];  // Planner / Teams chat reactions
$("#t-chat").addEventListener("click", async (e) => {
  const add = e.target.closest("[data-rxadd]");
  if (add) { const box = add.parentElement; if (box.querySelector(".rx-pick")) { box.querySelector(".rx-pick").remove(); return; }
    box.insertAdjacentHTML("beforeend", `<span class="rx-pick">${REACT.map((x) => `<button type="button" data-rx="${add.dataset.rxadd}" data-e="${x}" aria-label="${x}">${x}</button>`).join("")}</span>`); return; }
  const rx = e.target.closest("[data-rx]");
  if (rx) { try { await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/comments/${rx.dataset.rx}/react`, {emoji: rx.dataset.e}); await chatLoad(); } catch (err) { $("#t-msg").textContent = err.message; } return; }
  const b = e.target.closest("[data-rmc]"); if (!b) return; await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/comments/${b.dataset.rmc}`, undefined, "DELETE"); chatLoad(); });
$("#d-task .ti-tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-ti]"); if (b) tiTab(b.dataset.ti); });
$("#t-ms").addEventListener("change", () => { $("#t-type").value = $("#t-ms").checked ? "M" : "T"; });
$("#t-sm-man").addEventListener("change", smSync); $("#t-sm-auto").addEventListener("change", smSync);
$("#d-task").addEventListener("cancel", () => { S.focus = null; sendFocus(); });
$("#t-del").addEventListener("click", () => taskAction("del"));
// MS Project Recurring Task: the open task becomes a summary of N occurrences, using the Repeat pattern above
$("#t-recur").addEventListener("click", async () => {
  const u = $("#t-repeat").value, n = Math.max(1, +$("#t-repeatn").value || 1);
  if (!u) return toast(tr("Pilih pola di Ulangi dulu"), true);
  const cnt = +prompt(tr("Jumlah kejadian (2–500)"), "4"); if (!cnt) return;
  try { await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/recur`, {rule: n > 1 ? `${u}:${n}` : u, count: cnt}); closeTask(); await refresh(); } catch (err) { toast(err.message, true); }
});
// MS Project Resource > Level Resource / Clear Leveling
for (const [id, op] of [["#level-btn", "level"], ["#unlevel-btn", "clear"]]) $(id).addEventListener("click", async () => {
  try { const r = await api(`/api/timelines/${S.tl.id}/level`, {op}); toast(op === "level" ? `${tr("Diratakan")}: ${r.tasks} ${tr("tugas diberi leveling delay")}` : `${tr("Perataan dihapus")}: ${r.tasks}`); await refresh(); } catch (err) { toast(err.message, true); }
});
// MS Project Split Task (Task > Split Task): pause after N working days
$("#t-split").addEventListener("click", async () => {
  const t = S.tasks.find((x) => x.id === S.edit.id); if (!t) return;
  const has = !!t.custom?._split;
  const after = prompt(tr("Jeda setelah hari kerja ke- (kosongkan untuk menghapus semua split)"), has ? "" : "1"); if (after === null) return;
  const days = after.trim() ? prompt(tr("Lama jeda (hari kerja)"), "1") : "0"; if (days === null) return;
  try { await api(`/api/timelines/${S.tl.id}/tasks/${t.id}/split`, {after: +after || 0, days: +days || 0}); closeTask(); await refresh(); } catch (err) { toast(err.message, true); }
});
// Planner Filter > Clear all
$("#fclear").addEventListener("click", () => { for (const id of ["#q", "#state", "#prio", "#res", "#flabel", "#fbucket", "#fdue", "#fstart", "#fgoal"]) { const e = $(id); if (e) e.value = ""; } render(); });
// Planner task menu > Move task: to another timeline (with its subtasks)
$("#t-moveto").addEventListener("click", async () => {
  const tls = (await api("/api/timelines")).filter((x) => x.id !== S.tl.id && ["owner", "editor"].includes(x.role));
  if (!tls.length) return toast(tr("Tidak ada timeline lain yang bisa Anda ubah"), true);
  const pick = prompt(`${tr("Pindahkan ke timeline nomor:")}\n` + tls.map((x, i) => `${i + 1}. ${x.name}`).join("\n"), "1"); const tl = tls[(+pick || 0) - 1]; if (!tl) return;
  try { await api(`/api/timelines/${S.tl.id}/tasks/${S.edit.id}/moveto`, {timeline: tl.id}); closeTask(); toast(`${tr("Dipindahkan ke")} ${tl.name}`); await refresh(); } catch (err) { toast(err.message, true); }
});
$("#t-myday").addEventListener("click", async () => { try { await api(`/api/myday/${S.edit.id}`); toast(tr("Ditambahkan ke Hari saya")); } catch (err) { toast(err.message, true); } });
$("#t-dup").addEventListener("click", () => taskAction("dup"));
$("#t-dep-add").addEventListener("click", () => { const id = +$("#t-dep-task").value; if (!id) return; S.edit.preds = S.edit.preds.filter((p) => p.id !== id).concat({id, type: $("#t-dep-type").value, lag: +$("#t-dep-lag").value || 0}); predList(); });
$("#t-preds").addEventListener("click", (e) => { const b = e.target.closest("[data-rm]"); if (!b) return; S.edit.preds.splice(+b.dataset.rm, 1); predList(); });
for (const id of ["#t-start", "#t-finish"]) $(id).addEventListener("change", () => { S.dirtyDates = true; });
$("#t-dur").addEventListener("input", () => { S.dirtyDates = false; });
$("#share-btn").addEventListener("click", async () => { shareTable(); $("#s-msg").textContent = ""; $("#d-share").showModal(); });
$("#s-user").addEventListener("input", async (e) => { const q = e.target.value.trim(); if (q.length < 2) return; const us = await api(`/api/users?q=${encodeURIComponent(q)}`); $("#s-users").innerHTML = us.map((u) => `<option value="${esc(u.username)}">${esc(u.name)}</option>`).join(""); });
$("#s-add").addEventListener("click", share);
$("#s-table").addEventListener("click", async (e) => { const b = e.target.closest("[data-rm]"); if (!b) return; try { await api(`/api/timelines/${S.tl.id}/members/${b.dataset.rm}`, undefined, "DELETE"); S.tl.members = S.tl.members.filter((m) => m.id !== +b.dataset.rm); shareTable(); } catch (err) { $("#s-msg").textContent = err.message; } });
$("#s-close").addEventListener("click", () => $("#d-share").close());
$("#set-btn").addEventListener("click", () => openSettings(S.tl.role === "owner" ? "gen" : "disp"));
$("#g-save").addEventListener("click", saveSettings);

$("#g-archive").addEventListener("click", async () => { if (!confirm("Arsipkan timeline ini untuk semua anggota? Data tidak dihapus.")) return; try { await api(`/api/timelines/${S.tl.id}/archive`, {}); $("#d-set").close(); location.hash = "#/"; } catch (err) { $("#g-msg").textContent = err.message; } });
$("#audit-btn").addEventListener("click", openAudit);
$("#a-close").addEventListener("click", () => $("#d-audit").close());
// ---- dashboard tabs, export / import, print, display options --------------------------------------------------------
$("#tab-list").addEventListener("click", () => { location.hash = "#/"; });
$("#tab-dash").addEventListener("click", () => { location.hash = "#/dashboard"; });
for (const id of ["prio", "res", "flabel", "fbucket", "fdue", "fstart", "fgoal"]) $("#" + id).addEventListener("change", render);
const fOpen = (on) => { $("#fpanel").hidden = !on; $("#fbtn").setAttribute("aria-expanded", String(on)); if (on) $("#fpanel select").focus(); };
$("#fbtn").addEventListener("click", () => fOpen($("#fpanel").hidden));
document.addEventListener("click", (e) => { if (!$("#fpanel").hidden && !e.target.closest(".fwrap")) fOpen(false); });
$("#fpanel").addEventListener("keydown", (e) => { if (e.key === "Escape") { fOpen(false); $("#fbtn").focus(); } });
$("#t-link").addEventListener("click", async () => { const u = `${location.origin}${location.pathname}#/t/${S.tl.id}/task/${S.edit.id}`; try { await navigator.clipboard.writeText(u); toast("Tautan disalin"); } catch { prompt(tr("Salin tautan"), u); } });
$("#group").value = V.group || "";
$("#group").addEventListener("change", () => { V.group = $("#group").value; localStorage.setItem("ms-view", JSON.stringify(V)); render(); });
function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], {type})); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const fileName = (s) => String(s).replace(/[^\w\- ]+/g, "_").trim() || "milestone";
async function backup(path, name) {
  try { const d = await api(path); download(`${fileName(name)}_${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(d, null, 2), "application/json"); toast("Backup JSON diunduh"); } catch (err) { toast(err.message, true); }
}
function exportCsv() {
  const cols = S.tl.custom_cols || [], w = new Map(S.tasks.map((t) => [t.id, t])), q = (v) => { const x = String(v ?? ""); return /[;"\n]/.test(x) ? `"${x.replace(/"/g, '""')}"` : x; };
  const head = ["WBS", "Tugas", "Tipe", "Level", "PIC", "Prioritas", "Status", "Status otomatis", "% Selesai", "Plan Start", "Plan End", "Durasi HK", "Work (jam)", "Baseline Start", "Baseline End", "Actual Start", "Actual End",
    "Dependency", "Penerus", "Constraint", "Tanggal constraint", "Biaya baseline", "Biaya tetap", "Estimasi biaya", "Aktual biaya", "Catatan", ...cols];
  const rows = S.tasks.map((t) => [t.wbs, t.name, t.milestone ? "Milestone" : t.parent ? "Induk" : "Tugas", t.level, t.resource, t.priority, t.status, STATE[stateOf(t)], t.pct ?? "", t.start, t.finish, t.duration ?? "", t.work ?? "",
    t.bstart, t.bfinish, t.astart, t.afinish, (t.preds || []).map((p) => `${w.get(p.id)?.wbs || "?"}${p.type}${p.lag ? (p.lag > 0 ? "+" : "") + p.lag : ""}`).join(" "), succOf(t.id).map((x) => x.wbs).join(" "),
    t.cons, t.cdate, t.bcost ?? "", t.fcost ?? "", t.parent ? "" : Math.round(estCost(t)), t.acost ?? "", t.notes, ...cols.map((c) => (t.custom || {})[c] || "")]);
  download(`${fileName(S.tl.name)}.csv`, "\ufeff" + [head, ...rows].map((r) => r.map(q).join(";")).join("\r\n"), "text/csv");  // ; and BOM: opens in Excel with Indonesian settings
  toast("File CSV diunduh");
}
async function importFile(e) {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try {
    let r;
    if (/\.(xml|xlsx)$/i.test(f.name)) {  // Microsoft Project XML or Microsoft Planner Excel export
      const xl = /\.xlsx$/i.test(f.name), res = await fetch(xl ? "/api/import/planner" : "/api/import/msproject", {method: "POST", headers: {"x-milestone": "1", "content-type": xl ? "application/octet-stream" : "application/xml"}, body: await f.arrayBuffer()});
      r = await res.json().catch(() => ({})); if (!res.ok) throw new Error(r.error || `Gagal (${res.status})`);
    } else r = await api("/api/import", JSON.parse(await f.text())); toast(`${r.timelines.length} timeline diimpor sebagai timeline baru`); $("#d-io").close(); location.hash = r.timelines.length === 1 ? `#/t/${r.timelines[0]}` : "#/"; route(); } catch (err) { toast(err.message, true); }
}
$("#backup-all").addEventListener("click", () => backup("/api/backup", "Milestone_backup"));
$("#io-btn").addEventListener("click", () => { $("#d-io").showModal(); plState(); });
// ---- Microsoft Planner sync (Graph) ----
async function plState() {
  $("#pl-plan").value = S.tl?.planner_plan ? `https://planner.cloud.microsoft/ui/web/v1/plan/${S.tl.planner_plan}` : $("#pl-plan").value;
  $("#pl-admin").hidden = !S.me?.is_admin; for (const id of ["pl-pull", "pl-push"]) $("#" + id).disabled = !canEdit();
  try { const s = await api("/api/settings/planner"); $("#pl-state").textContent = s.connected ? "Terhubung ke Microsoft Planner." : "Belum terhubung. Admin perlu menghubungkan akun Microsoft (bagian Koneksi).";
    if (S.me?.is_admin) { $("#pl-tenant").value = s.tenant || ""; $("#pl-client").value = s.client_id || ""; } } catch (err) { $("#pl-state").textContent = err.message; }
}
async function plRun(btn, path, msg) {
  const b = $("#" + btn); b.disabled = true; const old = b.textContent; b.textContent = "Memproses…";
  try { const r = await api(path, {plan: $("#pl-plan").value.trim()}); toast(msg(r)); if (r.timelines) { $("#d-io").close(); location.hash = `#/t/${r.timelines[0]}`; } else await refresh(); }
  catch (err) { toast(err.message, true); } finally { b.disabled = false; b.textContent = old; }
}
$("#pl-new").addEventListener("click", () => plRun("pl-new", "/api/import/planner-graph", () => "Plan Planner diimpor sebagai timeline baru"));
$("#pl-pull").addEventListener("click", () => plRun("pl-pull", `/api/timelines/${S.tl.id}/planner/pull`, (r) => `Dari Planner: ${r.updated} diperbarui, ${r.new} baru${r.gone ? `, ${r.gone} sudah tidak ada di Planner (tidak dihapus)` : ""}`));
$("#pl-push").addEventListener("click", () => { if (confirm("Kirim timeline ini ke Planner? Tugas di Planner akan dibuat atau diperbarui.")) plRun("pl-push", `/api/timelines/${S.tl.id}/planner/push`, (r) => `Ke Planner: ${r.new} baru, ${r.updated} diperbarui, ${r.bucket} bucket baru`); });
$("#pl-connect").addEventListener("click", async () => {
  try { const d = await api("/api/settings/planner/start", {tenant: $("#pl-tenant").value, client_id: $("#pl-client").value});
    $("#pl-code").textContent = `Buka ${d.verification_uri} dan masukkan kode ${d.user_code} dengan akun Microsoft yang punya akses ke plan.`;
    const poll = async () => { try { const r = await api("/api/settings/planner/poll", {}); if (r.status === "ok") { $("#pl-code").textContent = "Terhubung."; plState(); } else setTimeout(poll, d.interval * 1000); } catch (err) { $("#pl-code").textContent = err.message; } };
    setTimeout(poll, d.interval * 1000);
  } catch (err) { $("#pl-code").textContent = err.message; }
});
$("#pl-disc").addEventListener("click", async () => { await api("/api/settings/planner/disconnect", {}); plState(); });
$("#io-close").addEventListener("click", () => $("#d-io").close());
$("#io-csv").addEventListener("click", exportCsv);
$("#io-json").addEventListener("click", () => backup(`/api/timelines/${S.tl.id}/backup`, S.tl.name));
$("#io-all").addEventListener("click", () => backup("/api/backup", "Milestone_backup"));
$("#io-import").addEventListener("change", importFile);
$("#io-msp-import").addEventListener("change", importFile);
$("#io-pl-import").addEventListener("change", importFile);
$("#io-pl").addEventListener("click", async () => {
  try { const r = await fetch(`/api/timelines/${S.tl.id}/planner`); if (!r.ok) throw new Error(`Gagal (${r.status})`);
    download(`${fileName(S.tl.name)}-planner.xlsx`, await r.blob(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"); } catch (err) { toast(err.message, true); }
});
$("#io-msp").addEventListener("click", async () => {
  try { const r = await fetch(`/api/timelines/${S.tl.id}/msproject`); if (!r.ok) throw new Error(`Gagal (${r.status})`); download(`${fileName(S.tl.name)}.xml`, await r.blob(), "application/xml"); toast("File MS Project XML diunduh"); }
  catch (err) { toast(err.message, true); }
});
$("#print-btn").addEventListener("click", () => window.print());
const VCHK = ["act", "base", "prog", "late", "deps", "today", "we", "hol", "tbold", "crit", "pline"], VSEL = {actmode: "v-actmode", theme: "v-theme", rh: "v-rh", text: "v-text", label: "v-label", tsize: "v-tsize", tchars: "v-tchars", ws: "v-ws", wn: "v-wn", df: "v-df"};
const KPIS = [["tasks", "Total tugas"], ["done", "Selesai"], ["pct", "Progres proyek"], ["left", "Sisa waktu"], ["ecost", "Estimasi biaya"], ["acost", "Aktual biaya"], ["budget", "Anggaran"], ["prio", "Prioritas"]];
function viewForm() {
  $("#v-kpis").innerHTML = KPIS.map(([k, l]) => `<label class="inline"><input type="checkbox" data-kpi="${k}"${(V.kpis || []).includes(k) ? " checked" : ""}> ${l}</label>`).join("");
  $("#v-colors").innerHTML = COLORS.map(([g, list]) => `<fieldset><legend>${g}</legend>${list.map(([k, l, tg]) => `<div class="crow"><input type="color" id="v-c-${k}" value="${V.colors[k] || STUDIO[k]}" aria-label="Warna ${l}">`
    + (tg ? `<label class="inline"><input type="checkbox" id="v-${tg}"> ${l}</label>` : `<span>${l}</span>`) + `</div>`).join("")}</fieldset>`).join("");
  for (const k of VCHK) { const el = $("#v-" + k); if (el) el.checked = !!V[k]; }
  for (const [k, id] of Object.entries(VSEL)) $("#" + id).value = String(V[k]);
  for (const k of Object.keys(COLW)) $("#v-w-" + k).value = (V.colw || {})[k] || COLW[k];
}
function viewSave(e) {
  const id = e?.target?.id || "";
  if (!id.startsWith("v-") && !e?.target?.dataset?.kpi) return;
  if (id === "v-theme" && THEMES[e.target.value]) V.colors = {...STUDIO, ...THEMES[e.target.value]};
  else if (id.startsWith("v-c-")) { V.colors = {...V.colors, [id.slice(4)]: e.target.value}; $("#v-theme").value = "custom"; }
  for (const k of VCHK) { const el = $("#v-" + k); if (el) V[k] = el.checked; }
  for (const [k, sid] of Object.entries(VSEL)) V[k] = ["rh", "ws", "tsize", "tchars"].includes(k) ? +$("#" + sid).value : $("#" + sid).value;
  if (id === "v-actmode" && V.actmode === "columns") { const i = V.cols.indexOf("finish"); for (const c of ["afinish", "astart"]) if (!V.cols.includes(c)) V.cols.splice(i + 1, 0, c); }
  V.kpis = [...document.querySelectorAll("#v-kpis [data-kpi]:checked")].map((x) => x.dataset.kpi);
  V.colw = Object.fromEntries(Object.keys(COLW).map((k) => [k, Math.max(4, Math.min(400, +$("#v-w-" + k).value || COLW[k]))]));
  $("#label").value = V.label;
  localStorage.setItem("ms-view", JSON.stringify(V)); applyView(); viewForm(); render();
}
$("#row-menu").addEventListener("click", rowMenuClick);
document.addEventListener("click", (e) => { if (!$("#row-menu").hidden && !e.target.closest("#row-menu")) $("#row-menu").hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#row-menu").hidden = true; });
const menuBtn = $("#acct-menu-btn"), menu = $("#acct-menu");
const menuSet = (open) => { menu.hidden = !open; menuBtn.setAttribute("aria-expanded", String(open)); };
menuBtn.addEventListener("click", (e) => { e.stopPropagation(); menuSet(menu.hidden); });
menu.addEventListener("click", () => menuSet(false));
document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest(".menuwrap")) menuSet(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { menuSet(false); menuBtn.focus(); } });
$("#d-set").addEventListener("change", (e) => { if (e.target.closest('[data-pane="disp"]')) viewSave(e); else if (e.target.closest('[data-pane="cols"]')) colsSave(); });
$("#d-set .set-tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) setTab(b.dataset.tab); });
$("#c-table").addEventListener("click", (e) => { const b = e.target.closest("[data-mv]"); if (!b) return; const i = +b.dataset.mv, j = i + +b.dataset.d, o = S.colOrder; [o[i], o[j]] = [o[j], o[i]]; colsSave(); });
$("#p-table").addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  try {
    if (b.dataset.copy) { const r = await api(`/api/timelines/${b.dataset.copy}/copy`, {}); toast("Proyek diduplikasi"); $("#d-set").close(); location.hash = `#/t/${r.timelines[0]}`; }
    if (b.dataset.arch) { if (!confirm(`Arsipkan "${b.dataset.n}" untuk semua anggota? Data tidak dihapus.`)) return; await api(`/api/timelines/${b.dataset.arch}/archive`, {}); toast("Diarsipkan"); if (+b.dataset.arch === S.tl.id) { $("#d-set").close(); location.hash = "#/"; } else projTable(); }
  } catch (err) { toast(err.message, true); }
});
$("#p-all").addEventListener("click", () => backup("/api/backup", "Milestone_backup"));
$("#p-import").addEventListener("change", importFile);
$("#g-x").addEventListener("click", () => $("#d-set").close());
$("#v-close").addEventListener("click", () => $("#d-set").close());
$("#v-reset").addEventListener("click", () => { V = {...VDEF, colors: {...STUDIO}}; localStorage.removeItem("ms-view"); applyView(); viewForm(); render(); });
$("#label").value = V.label;
// ---- email reminders ------------------------------------------------------------------------------------------------
$("#me-mail").addEventListener("click", async () => {
  const v = prompt("Email Anda untuk pengingat tugas (kosongkan untuk berhenti)", S.me.email || ""); if (v === null) return;
  try { await api("/api/me/email", {email: v}, "PUT"); S.me.email = v.trim(); toast("Email disimpan"); } catch (err) { toast(err.message, true); }
});
const MAILF = {enabled: "m-enabled", sender: "m-sender", sender_name: "m-sname", host: "m-host", port: "m-port", security: "m-sec", username: "m-user", hour: "m-hour", days_ahead: "m-days", late: "m-late", soon: "m-soon", base_url: "m-url", auth: "m-auth", tenant: "m-tenant", client_id: "m-client", oauth_flow: "m-flow"};
function mailForm() {
  const b = {}; for (const [k, id] of Object.entries(MAILF)) { const el = $("#" + id); b[k] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value; }
  if ($("#m-pw").value) b.password = $("#m-pw").value;
  if ($("#m-secret").value) b.client_secret = $("#m-secret").value; return b;
}
function mailAuthUI(s) {
  const oa = $("#m-auth").value === "oauth", app = $("#m-flow").value === "app";
  document.querySelectorAll("#d-mail .m-oa").forEach(el => { el.hidden = !oa; });
  document.querySelectorAll("#d-mail .m-pwd").forEach(el => { el.hidden = oa; });
  $("#d-mail .m-app").hidden = !oa || !app; $("#d-mail .m-dev").hidden = !oa || app;
  if (s) {
    $("#m-secret").value = ""; $("#m-secret").placeholder = s.secret_set ? "tersimpan; kosongkan bila tidak diganti" : "belum diisi";
    $("#m-oastate").textContent = s.refresh_set ? "Akun Microsoft terhubung." : "Akun Microsoft belum terhubung.";
    $("#m-disc").hidden = !s.refresh_set;
  }
}
$("#m-auth").addEventListener("change", () => mailAuthUI());
$("#m-flow").addEventListener("change", () => mailAuthUI());
let oaTimer = null;
$("#m-connect").addEventListener("click", async () => {
  clearTimeout(oaTimer);
  try {
    const d = await api("/api/settings/email/oauth/start", mailForm());
    mailMsg(`Buka ${d.verification_uri}, masuk sebagai akun pengirim, lalu ketik kode ${d.user_code}. Menunggu…`);
    window.open(d.verification_uri, "_blank", "noopener");
    const poll = async () => {
      try {
        const r = await api("/api/settings/email/oauth/poll", {});
        if (r.status === "ok") { mailMsg("Akun Microsoft terhubung. Tekan Kirim email tes."); mailAuthUI(await api("/api/settings/email")); return; }
        oaTimer = setTimeout(poll, d.interval * 1000);
      } catch (err) { mailMsg(err.message, true); }
    };
    oaTimer = setTimeout(poll, d.interval * 1000);
  } catch (err) { mailMsg(err.message, true); }
});
$("#m-disc").addEventListener("click", async () => {
  if (!confirm("Putuskan akun Microsoft? Pengingat tidak terkirim sampai dihubungkan lagi.")) return;
  try { await api("/api/settings/email/oauth/disconnect", {}); mailAuthUI(await api("/api/settings/email")); mailMsg("Akun Microsoft diputus."); } catch (err) { mailMsg(err.message, true); }
});
// SMTP presets: fill server, port, security and sign-in method; the hint says what the provider needs
const SMTP_PRESETS = {
  m365: {host: "smtp.office365.com", port: 587, security: "starttls", auth: "oauth", user: "sender", hint: "Disarankan OAuth 2.0 (Tenant ID dan Client ID dari IT). Metode password butuh SMTP AUTH diizinkan untuk mailbox ini."},
  outlook: {host: "smtp-mail.outlook.com", port: 587, security: "starttls", auth: "password", user: "sender", hint: "Akun pribadi Microsoft. Login password bisa ditolak karena Microsoft menghentikan basic auth; pakai Gmail bila gagal."},
  gmail: {host: "smtp.gmail.com", port: 587, security: "starttls", auth: "password", user: "sender", hint: "Aktifkan Verifikasi 2 Langkah, lalu buat App password di myaccount.google.com → Keamanan, dan isi di kolom password."},
  gws: {host: "smtp.gmail.com", port: 587, security: "starttls", auth: "password", user: "sender", hint: "Akun Google Workspace: pakai App password (Verifikasi 2 Langkah aktif), atau SMTP relay smtp-relay.gmail.com yang disiapkan admin."},
  yahoo: {host: "smtp.mail.yahoo.com", port: 465, security: "ssl", auth: "password", user: "sender", hint: "Buat App password di pengaturan Keamanan akun Yahoo, lalu isi di kolom password."},
  icloud: {host: "smtp.mail.me.com", port: 587, security: "starttls", auth: "password", user: "sender", hint: "Buat app-specific password di account.apple.com. Alamat pengirim harus alamat @icloud.com milik akun itu."},
  zoho: {host: "smtp.zoho.com", port: 465, security: "ssl", auth: "password", user: "sender", hint: "Akun di pusat data lain memakai server lain (mis. smtp.zoho.eu). Dengan 2FA aktif, pakai App password."},
  brevo: {host: "smtp-relay.brevo.com", port: 587, security: "starttls", auth: "password", user: "", hint: "Username dan password: SMTP login dan SMTP key dari Brevo → SMTP & API. Alamat pengirim harus diverifikasi di Brevo."},
  sendgrid: {host: "smtp.sendgrid.net", port: 587, security: "starttls", auth: "password", user: "apikey", hint: "Username selalu apikey; password berisi API key SendGrid. Alamat pengirim harus diverifikasi (Sender Identity)."},
  mailgun: {host: "smtp.mailgun.org", port: 587, security: "starttls", auth: "password", user: "", hint: "Username dan password SMTP dari domain Anda di Mailgun. Akun region EU memakai smtp.eu.mailgun.org."},
  ses: {host: "email-smtp.ap-southeast-1.amazonaws.com", port: 587, security: "starttls", auth: "password", user: "", hint: "Ganti ap-southeast-1 dengan region SES Anda. Username dan password: SMTP credentials dari konsol SES (bukan access key biasa)."},
  postmark: {host: "smtp.postmarkapp.com", port: 587, security: "starttls", auth: "password", user: "", hint: "Username dan password sama-sama Server API Token dari Postmark. Alamat pengirim harus diverifikasi."},
  other: {hint: "Isi server, port dan keamanan sesuai petunjuk penyedia email Anda."},
};
function presetOf(s) {
  for (const [k, p] of Object.entries(SMTP_PRESETS)) if (p.host && p.host === s.host && p.port === Number(s.port)) return k === "gws" ? "gmail" : k;
  return s.host ? "other" : "";
}
$("#m-preset").addEventListener("change", () => {
  const p = SMTP_PRESETS[$("#m-preset").value];
  $("#m-hint").hidden = !p; if (!p) return;
  $("#m-hint").textContent = p.hint;
  if (p.host) {
    $("#m-host").value = p.host; $("#m-port").value = p.port; $("#m-sec").value = p.security; $("#m-auth").value = p.auth;
    $("#m-user").value = p.user === "sender" ? $("#m-sender").value : p.user;
    mailAuthUI();
  }
});
$("#m-sender").addEventListener("change", () => {
  const p = SMTP_PRESETS[$("#m-preset").value];
  if (p && p.user === "sender") $("#m-user").value = $("#m-sender").value;
});
function mailMsg(t, bad) { $("#m-msg").textContent = t; $("#m-msg").className = "small full " + (bad ? "err" : "good"); }
$("#mail-btn").addEventListener("click", async () => {
  try {
    const s = await api("/api/settings/email");
    for (const [k, id] of Object.entries(MAILF)) { const el = $("#" + id); if (el.type === "checkbox") el.checked = !!s[k]; else el.value = s[k] ?? ""; }
    $("#m-pw").value = ""; $("#m-pw").placeholder = s.password_set ? "tersimpan; kosongkan bila tidak diganti" : "belum diisi";
    mailAuthUI(s); $("#m-preset").value = presetOf(s); $("#m-hint").hidden = true; $("#m-to").value = S.me.email || ""; mailMsg(""); if (!s.base_url) $("#m-url").value = location.origin;
    $("#d-mail").showModal();
  } catch (err) { toast(err.message, true); }
});
$("#m-cancel").addEventListener("click", () => { clearTimeout(oaTimer); $("#d-mail").close(); });
$("#m-save").addEventListener("click", async () => {
  try { const s = await api("/api/settings/email", mailForm(), "PUT"); $("#m-pw").value = ""; $("#m-pw").placeholder = s.password_set ? "tersimpan; kosongkan bila tidak diganti" : "belum diisi"; mailAuthUI(s); mailMsg("Pengaturan disimpan."); } catch (err) { mailMsg(err.message, true); }
});
$("#m-test").addEventListener("click", async () => {
  mailMsg("Mengirim…");
  try { await api("/api/settings/email", mailForm(), "PUT"); $("#m-pw").value = ""; const r = await api("/api/settings/email/test", {to: $("#m-to").value}); mailMsg(`Email tes terkirim ke ${r.to}. Cek kotak masuk (dan folder spam).`); } catch (err) { mailMsg(err.message, true); }
});
$("#m-run").addEventListener("click", async () => {
  if (!confirm("Kirim email pengingat ke semua orang yang punya tugas terlambat atau segera jatuh tempo sekarang?")) return;
  mailMsg("Mengirim…");
  try { await api("/api/settings/email", mailForm(), "PUT"); const r = await api("/api/settings/email/run", {}); mailMsg(`${r.sent} email pengingat terkirim.`); } catch (err) { mailMsg(err.message, true); }
});
$("#g-lang").addEventListener("change", () => { localStorage.setItem("ms-lang", $("#g-lang").value); location.reload(); });
window.addEventListener("hashchange", route);
route();
})();

