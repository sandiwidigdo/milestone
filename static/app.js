"use strict";
// Milestone browser app: timelines shared by many accounts, edited together.
// Every edit is one request on one task with its version; the server answers 409 when someone else changed it first.
// A WebSocket per open timeline announces new revisions; the page then fetches only the changed rows.
(() => {
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const BLN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];
const DAY = 86400000, RH = 22, HEAD = 40;
const ms = (iso) => Date.parse(iso + "T00:00:00Z");
const tgl = (iso) => { if (!iso) return "–"; const [y, m, d] = iso.split("-"); return `${+d} ${BLN[+m - 1]} ${y}`; };
const tglS = (iso) => { if (!iso) return "–"; const [y, m, d] = iso.split("-"); return `${d} ${BLN[+m - 1].slice(0, 3)} ${y.slice(2)}`; };
const nf = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 1});
const pc = (v) => v == null ? "–" : nf.format(v) + " %";
const STATE = {late: "Terlambat", progress: "Berjalan", planned: "Belum mulai", done: "Selesai"};
const S = {me: null, tl: null, tasks: [], rev: 0, fold: new Set(), ws: null, peers: new Map(), focus: null, edit: null};

async function api(path, body, method) {
  const opt = {method: method || (body === undefined ? "GET" : "POST"), headers: {"x-milestone": "1"}};
  if (body !== undefined) { opt.headers["content-type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") { show("login"); throw new Error(data.error || "Silakan login"); }
  if (!r.ok) { const e = new Error(data.error || `Gagal (${r.status})`); e.status = r.status; e.data = data; throw e; }
  return data;
}
let toastT;
function toast(msg, bad) { const t = $("#toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 3500); }
function show(v) { document.querySelectorAll(".view").forEach((x) => { x.hidden = x.id !== "v-" + v; }); for (const id of ["logout", "pw-btn"]) $("#" + id).hidden = v === "login"; $("#users-btn").hidden = $("#mail-btn").hidden = !S.me?.is_admin || v === "login"; $("#me-mail").hidden = v === "login"; }
const canEdit = () => S.tl && ["owner", "editor"].includes(S.tl.role);

// ---- routing: #/ list, #/t/<id> timeline, #/users ------------------------------------------------------------------
async function route() {
  try { S.me = await api("/api/me"); } catch { return show("login"); }
  const h = location.hash;
  closeWs();
  if (h.startsWith("#/t/")) return openTimeline(+h.slice(4));
  if (h === "#/users" && S.me.is_admin) return openUsers();
  return openList();
}

async function openList() {
  show("list"); $("#crumb").textContent = ""; $("#online").textContent = "";
  const d = await api("/api/timelines");
  $("#tl-cards").innerHTML = d.timelines.map((t) => { const s = t.summary;
    return `<a class="card tl" href="#/t/${t.id}"><h2>${esc(t.name)}</h2><div class="big">${pc(s.pct)}</div>
      <div class="pbar"><span data-w="${Math.round(s.pct || 0)}"></span></div>
      <p class="muted small">${s.tasks} tugas · ${s.done} selesai · ${s.late} terlambat<br>${tgl(s.start)} – ${tgl(s.finish)}<br>${t.members} anggota · peran ${esc(t.role)}</p></a>`; }).join("")
    || `<p class="muted">Belum ada timeline. Buat baru atau impor backup Project Monitoring dari dashboard.</p>`;
  document.querySelectorAll(".pbar span").forEach((b) => { b.style.width = b.dataset.w + "%"; });
}

// ---- timeline -----------------------------------------------------------------------------------------------------
async function openTimeline(id) {
  const d = await api(`/api/timelines/${id}`);
  S.tl = d; S.tasks = d.tasks; S.rev = d.rev; S.peers.clear(); S.fold.clear();
  show("tl"); render(); toToday(); openWs(id);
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

function visible() {
  const f = $("#state").value, q = $("#q").value.trim().toLowerCase(), ts = S.tasks;
  const hit = (t) => !t.parent && (!f || stateOf(t) === f) && (!q || `${t.wbs} ${t.name} ${t.resource} ${t.notes}`.toLowerCase().includes(q));
  const keep = ts.map(() => false);
  ts.forEach((t, i) => { if ((!f && !q) || hit(t)) { keep[i] = true; for (let j = i - 1, lv = t.level; j >= 0 && lv > 0; j--) if (ts[j].level < lv) { keep[j] = true; lv = ts[j].level; } } });
  const out = []; let hide = -1;
  ts.forEach((t, i) => { if (hide >= 0 && t.level > hide) return; hide = -1; if (!keep[i]) return; out.push(t); if (t.parent && S.fold.has(t.id)) hide = t.level; });
  return out;
}

function kpis() {
  const leaves = S.tasks.filter((t) => !t.parent), c = {done: 0, late: 0, progress: 0, planned: 0};
  leaves.forEach((t) => { c[stateOf(t)]++; });
  const tops = S.tasks.filter((t) => !t.level && t.start), dd = (t) => (ms(t.finish) - ms(t.start)) / DAY + 1;
  const w = tops.reduce((a, t) => a + dd(t), 0), pct = w ? tops.reduce((a, t) => a + dd(t) * (t.pct || 0), 0) / w : null;
  const fin = S.tasks.reduce((a, t) => t.finish && t.finish > a ? t.finish : a, ""), left = fin ? Math.round((ms(fin) - ms(S.tl.today)) / DAY) : null;
  const cur = S.tl.currency + " ", sum = (k) => leaves.reduce((a, t) => a + (+t[k] || 0), 0), money = (v) => cur + new Intl.NumberFormat("id-ID").format(v);
  const k = (lbl, val, sub, cls = "") => `<div class="kpi"><div class="lbl">${lbl}</div><div class="val ${cls}">${val}</div><div class="muted small">${sub}</div></div>`;
  $("#kpis").innerHTML = k("Total tugas", leaves.length, `${c.progress} berjalan · ${c.planned} belum mulai`) + k("Selesai", c.done, `${c.late} terlambat`, "good")
    + k("Progres proyek", pc(pct), "berbobot durasi") + k("Sisa waktu", left == null ? "–" : left >= 0 ? `${left} hari` : `lewat ${-left} hari`, fin ? `selesai ${tgl(fin)}` : "", left != null && left < 0 ? "bad" : "warn")
    + k("Estimasi biaya", money(sum("fcost")), `baseline ${money(sum("bcost"))}`) + k("Aktual biaya", money(sum("acost")), "", sum("acost") > sum("fcost") && sum("fcost") ? "bad" : "");
}

// ---- Gantt grid: frozen task columns and date header ---------------------------------------------------------------
const SCALE = {day: 22, week: 7, month: 2, quarter: 0.75, year: 0.3};
const Qr = (d) => Math.floor(d.getUTCMonth() / 3) + 1;
function header(lo, hi, x, scale, W) {
  let g = `<rect width="${W}" height="${HEAD}" class="hbg"/>`; const now = new Date(ms(S.tl.today));
  for (let t = lo; t < hi; t += DAY) {
    const d = new Date(t), iso = d.toISOString().slice(0, 10), xx = x(iso), dd = d.getUTCDate(), m = d.getUTCMonth(), y = d.getUTCFullYear();
    if (scale === "day" || scale === "week") {
      if (dd === 1 || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 3}" y="14" class="h b">${BLN[m].slice(0, 3)}-${String(y).slice(2)}</text>`;
      if (scale === "day") g += `<text x="${xx + 11}" y="33" class="h c${iso === S.tl.today ? " now" : ""}">${dd}</text>`;
      else if (d.getUTCDay() === 1) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 24.5}" y="33" class="h c${now >= d && now < new Date(t + 7 * DAY) ? " now" : ""}">W${Math.ceil(dd / 7)}</text>`;
    } else if (scale === "month" || scale === "quarter") {
      if ((m === 0 && dd === 1) || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 3}" y="14" class="h b">${y}</text>`;
      if (scale === "month" && dd === 1) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 30}" y="33" class="h c${now.getUTCMonth() === m && now.getUTCFullYear() === y ? " now" : ""}">${BLN[m].slice(0, 3)}</text>`;
      if (scale === "quarter" && dd === 1 && m % 3 === 0) g += `<line x1="${xx}" y1="20" x2="${xx}" y2="${HEAD}" class="gl"/><text x="${xx + 34}" y="33" class="h c${Qr(now) === Qr(d) && now.getUTCFullYear() === y ? " now" : ""}">Q${Qr(d)}</text>`;
    } else if ((m === 0 && dd === 1) || t === lo) g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${HEAD}" class="gl m"/><text x="${xx + 55}" y="26" class="h c b${now.getUTCFullYear() === y ? " now" : ""}">${y}</text>`;
  }
  return g;
}

function body(tasks, lo, hi, x, scale, W) {
  const label = $("#label").value, H = tasks.length * 2 * RH; let g = "";
  tasks.forEach((t, i) => { if (t.parent) g += `<rect y="${i * 2 * RH}" width="${W}" height="${2 * RH}" class="parbg"/>`; g += `<line x1="0" y1="${(i + 1) * 2 * RH}" x2="${W}" y2="${(i + 1) * 2 * RH}" class="gl"/>`; });
  for (let t = lo; t < hi; t += DAY) {
    const d = new Date(t), xx = x(d.toISOString().slice(0, 10));
    if (scale === "day" && d.getUTCDay() % 6 === 0) g += `<rect x="${xx}" width="22" height="${H}" class="we"/>`;
    if (((scale === "week" || scale === "day") && d.getUTCDay() === 1) || (scale === "month" && d.getUTCDate() === 1) || (scale === "quarter" && d.getUTCDate() === 1 && d.getUTCMonth() % 3 === 0) || (scale === "year" && d.getUTCDate() === 1 && !d.getUTCMonth()))
      g += `<line x1="${xx}" y1="0" x2="${xx}" y2="${H}" class="gl v"/>`;
  }
  tasks.forEach((t, i) => {
    const y = i * 2 * RH, pct = Math.max(0, Math.min(100, t.pct || 0)), late = stateOf(t) === "late";
    if (t.start && t.finish) {
      const x0 = x(t.start), w = Math.max(4, x(t.finish, 1) - x0), tip = `${esc(t.wbs)} ${esc(t.name)}: ${tgl(t.start)} – ${tgl(t.finish)} · ${pc(t.pct)}`;
      if (t.milestone) g += `<path d="M${x0 + 2} ${y + 3}l8 8-8 8-8-8z" class="ms"><title>${tip}</title></path>`;
      else {
        g += `<rect x="${x0}" y="${y + 3}" width="${w}" height="${RH - 6}" rx="2" class="plan${t.parent ? " par" : ""}${late ? " late" : ""}"><title>${tip}</title></rect>`;
        if (pct) g += `<rect x="${x0}" y="${y + 3}" width="${w * pct / 100}" height="${RH - 6}" rx="2" class="prog"/>`;
        if (label === "inside") { const txt = `${Math.round(pct)}%${w > 60 ? " — " + t.name : ""}`, fit = Math.floor((w - 8) / 6.2); if (fit >= 3) g += `<text x="${x0 + 4}" y="${y + 15}" class="in">${esc(txt.length > fit ? txt.slice(0, fit - 1) + "…" : txt)}</text>`; }
        if (label === "outside") g += `<text x="${x0 + w + 5}" y="${y + 15}" class="out">${esc(t.wbs)} ${esc(t.name)} (${Math.round(pct)}%)</text>`;
      }
    }
    if (t.astart) {
      const ae = t.afinish || (pct >= 100 ? t.finish : S.tl.today), x0 = x(t.astart), w = Math.max(4, x(ae, 1) - x0);
      g += `<rect x="${x0}" y="${y + RH + 4}" width="${w}" height="${RH - 8}" rx="2" class="act${t.afinish && t.finish && t.afinish > t.finish ? " late" : ""}"><title>ACTUAL ${tgl(t.astart)} – ${t.afinish ? tgl(t.afinish) : "berjalan"}</title></rect>`;
      if (label === "inside" && w > 44) g += `<text x="${x0 + 4}" y="${y + RH + 14}" class="in a">ACTUAL</text>`;
    }
  });
  const row = new Map(tasks.map((t, i) => [t.id, i]));
  tasks.forEach((t, i) => (t.preds || []).forEach((q) => {
    const j = row.get(q.id), a = tasks[j]; if (j == null || !a.start || !t.start) return;
    const x1 = q.type[0] === "F" ? x(a.finish, 1) : x(a.start), y1 = j * 2 * RH + RH / 2, toS = q.type[1] === "S", x2 = toS ? x(t.start) : x(t.finish, 1), y2 = i * 2 * RH + RH / 2;
    const mx = toS ? Math.min(x1 + 6, x2 - 6) : Math.max(x1 + 6, x2 + 6);
    g += `<path d="M${x1} ${y1}H${mx}V${y2}H${toS ? x2 - 6 : x2 + 6}" class="dep"/><path d="M${x2} ${y2}l${toS ? -5 : 5} -3v6z" class="arr"/>`;
  }));
  const xt = x(S.tl.today);
  return g + `<line x1="${xt}" y1="0" x2="${xt}" y2="${H}" class="nowl"/>`;
}

function left(tasks) {
  const ed = canEdit();
  const head = `<table class="lt"><thead><tr><th class="c-n">WBS / Tugas</th><th class="c-t">Tipe</th><th class="c-d">Start</th><th class="c-d">End</th><th class="c-h" title="Hari kerja">HK</th><th class="c-p">%</th>${ed ? `<th class="c-a">Aksi</th>` : ""}</tr></thead></table>`;
  const rows = tasks.map((t) => {
    const chev = t.parent ? `<button type="button" class="link tog" data-id="${t.id}" aria-label="Lipat / buka">${S.fold.has(t.id) ? "▶" : "▼"}</button>` : `<span class="tsp"></span>`;
    const act = ed ? `<td class="c-a" rowspan="2">${[["out", "←", "Naikkan level"], ["in", "→", "Turunkan level"], ["up", "↑", "Pindah ke atas"], ["down", "↓", "Pindah ke bawah"]].map(([k, s, l]) => `<button type="button" class="link rop" data-op="${k}" data-id="${t.id}" title="${l}" aria-label="${l}">${s}</button>`).join("")}`
      + (t.parent ? "" : `<label class="chk" title="Tandai selesai"><input type="checkbox" class="done" data-id="${t.id}"${(t.pct || 0) >= 100 ? " checked" : ""} aria-label="Tandai selesai ${esc(t.wbs)}"></label>`) + "</td>" : "";
    const cls = `row-${t.id} ${t.parent ? "par" : ""}`;
    return `<tr class="r1 ${cls}"><td class="c-n l${Math.min(5, t.level)}" rowspan="2">${chev}<span class="wbs">${esc(t.wbs)}</span>${t.milestone ? "◆ " : ""}<button type="button" class="link open" data-id="${t.id}" title="${esc(t.name)}">${esc(t.name)}</button></td>`
      + `<td class="c-t plan">PLAN</td><td class="c-d">${tglS(t.start)}</td><td class="c-d">${tglS(t.finish)}</td><td class="c-h" rowspan="2">${t.duration ?? "–"}</td><td class="c-p${stateOf(t) === "late" ? " bad" : ""}" rowspan="2">${t.pct == null ? "–" : Math.round(t.pct) + "%"}</td>${act}</tr>`
      + `<tr class="r2 ${cls}"><td class="c-t act">ACTUAL</td><td class="c-d muted">${tglS(t.astart)}</td><td class="c-d muted">${tglS(t.afinish)}</td></tr>`;
  }).join("");
  return [head, `<table class="lt"><tbody>${rows}</tbody></table>`];
}

function gantt() {
  const tasks = visible(), scale = $("#scale").value, ppd = SCALE[scale];
  if (!S.tasks.length) return `<p class="muted empty">Belum ada tugas.${canEdit() ? " Tambah dengan + Tugas." : ""}</p>`;
  const dates = S.tasks.flatMap((t) => [t.start, t.finish, t.astart, t.afinish]).filter(Boolean).concat(S.tl.today);
  const pad = {day: 7, week: 14, month: 31, quarter: 92, year: 366}[scale];
  const lo = Math.min(...dates.map(ms)) - pad * DAY, hi = Math.max(...dates.map(ms)) + 2 * pad * DAY;
  const x = (iso, end) => ((ms(iso) - lo) / DAY + (end ? 1 : 0)) * ppd, W = Math.round((hi - lo) / DAY * ppd) + 320, H = tasks.length * 2 * RH;
  S.todayX = x(S.tl.today);
  const [lh, lb] = left(tasks);
  return `<div class="g"><div class="hrow"><div class="lh">${lh}</div><div><svg width="${W}" height="${HEAD}" aria-hidden="true">${header(lo, hi, x, scale, W)}</svg></div></div>`
    + `<div class="brow"><div class="lb">${lb}</div><div><svg width="${W}" height="${H}" role="img" aria-label="Gantt ${esc(S.tl.name)}">${body(tasks, lo, hi, x, scale, W)}</svg></div></div></div>`;
}

function render() {
  if (!S.tl) return;
  $("#tl-name").textContent = S.tl.name; $("#crumb").textContent = "› " + S.tl.name;
  $("#tl-role").textContent = {owner: "Owner", editor: "Editor", viewer: "Viewer (lihat saja)"}[S.tl.role];
  $("#edit-tools").hidden = !canEdit(); $("#share-btn").hidden = $("#set-btn").hidden = S.tl.role !== "owner";
  kpis();
  const g = $("#gantt"), sx = g.scrollLeft, sy = g.scrollTop;
  g.innerHTML = gantt(); g.scrollLeft = sx; g.scrollTop = sy;
  peers();
}
function toToday() { const g = $("#gantt"); g.scrollLeft = Math.max(0, (S.todayX || 0) - (g.clientWidth - 660) / 3); }

// ---- task form ------------------------------------------------------------------------------------------------------
const FIELDS = ["name", "resource", "priority", "status", "pct", "start", "finish", "astart", "afinish", "bstart", "bfinish", "cons", "cdate", "bcost", "fcost", "acost", "notes"];
function openTask(id, milestone) {
  const t = id ? S.tasks.find((x) => x.id === id) : null;
  S.edit = {id: t?.id ?? null, version: t?.version, preds: (t?.preds || []).map((p) => ({...p})), after: S.focus};
  $("#t-title").textContent = t ? `${t.wbs} ${t.name}` : milestone ? "Tambah milestone" : "Tambah tugas";
  $("#t-priority").innerHTML = S.tl.priorities.map((p) => `<option value="${esc(p)}">${esc(p || "(tanpa prioritas)")}</option>`).join("");
  $("#t-status").innerHTML = S.tl.statuses.map((p) => `<option value="${esc(p)}">${esc(p || "(otomatis)")}</option>`).join("");
  for (const k of FIELDS) $("#t-" + k).value = t ? (t[k] ?? "") : "";
  if (!t) { $("#t-name").value = ""; $("#t-start").value = S.tl.today; $("#t-pct").value = 0; }
  $("#t-type").value = (t ? t.milestone : milestone) ? "M" : "T"; $("#t-dur").value = t && !t.milestone ? t.duration ?? "" : "";
  const parent = !!t?.parent, ro = !canEdit();
  for (const k of ["start", "finish", "pct", "dur", "type"]) $("#t-" + k).disabled = parent || ro;
  document.querySelectorAll("#d-task input, #d-task select, #d-task textarea").forEach((el) => { if (ro) el.disabled = true; else if (!["t-start", "t-finish", "t-pct", "t-dur", "t-type"].includes(el.id)) el.disabled = false; });
  $("#t-save").hidden = $("#t-del").hidden = $("#t-dup").hidden = ro; if (!t) $("#t-del").hidden = $("#t-dup").hidden = true;
  $("#t-dep-task").innerHTML = `<option value="">-- Pilih predecessor --</option>` + S.tasks.filter((x) => x.id !== t?.id).map((x) => `<option value="${x.id}">${esc(x.wbs)} - ${esc(x.name)}</option>`).join("");
  predList(); $("#t-msg").textContent = "";
  const who = t && busyBy(t.id); $("#t-busy").hidden = !who; $("#t-busy").textContent = who ? `${who} juga sedang membuka tugas ini. Yang menyimpan kedua akan diminta memuat isi terbaru.` : "";
  S.focus = t?.id ?? null; sendFocus(); S.dirtyDates = false;
  $("#d-task").showModal();
}
function predList() {
  const w = new Map(S.tasks.map((t) => [t.id, t]));
  $("#t-preds").innerHTML = S.edit.preds.map((p, i) => `<li>${esc(w.get(p.id)?.wbs || "?")} ${esc(w.get(p.id)?.name || "")} · ${p.type}${p.lag ? (p.lag > 0 ? "+" : "") + p.lag : ""} <button type="button" class="link" data-rm="${i}" aria-label="Hapus dependency">✕</button></li>`).join("") || `<li class="muted">Tidak ada dependency</li>`;
}
function formFields() {
  const f = {}, t = S.edit.id ? S.tasks.find((x) => x.id === S.edit.id) : null;
  for (const k of FIELDS) { const el = $("#t-" + k); if (el.disabled) continue; const v = el.value; f[k] = ["pct", "bcost", "fcost", "acost"].includes(k) ? (v === "" ? null : +v) : v || (["start", "finish", "astart", "afinish", "bstart", "bfinish", "cdate"].includes(k) ? null : ""); }
  if (!$("#t-type").disabled) f.milestone = $("#t-type").value === "M";
  if (!$("#t-dur").disabled && $("#t-dur").value && !S.dirtyDates && !f.milestone) f.duration = +$("#t-dur").value;
  f.preds = S.edit.preds;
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
  const b = e.target.closest("button"); if (!b) return;
  const id = +b.dataset.id;
  if (b.classList.contains("tog")) { S.fold.has(id) ? S.fold.delete(id) : S.fold.add(id); return render(); }
  if (b.classList.contains("open")) return openTask(id);
  if (b.classList.contains("rop")) { try { const r = await api(`/api/timelines/${S.tl.id}/tasks/${id}/move`, {op: b.dataset.op}); if (r.ok) await refresh(); } catch (err) { toast(err.message, true); } }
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
function openSettings() {
  const cal = S.tl.calendar; $("#g-name").value = S.tl.name; $("#g-cur").value = S.tl.currency;
  $("#g-days").innerHTML = [6, 0, 1, 2, 3, 4, 5].map((i) => `<label class="inline"><input type="checkbox" value="${i}"${cal.days.includes(i) ? " checked" : ""}> ${["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"][i]}</label>`).join("");
  $("#g-hol").value = cal.holidays.join("\n"); $("#g-msg").textContent = ""; $("#d-set").showModal();
}
async function saveSettings() {
  try {
    await api(`/api/timelines/${S.tl.id}`, {name: $("#g-name").value, currency: $("#g-cur").value,
      calendar: {days: [...document.querySelectorAll("#g-days input:checked")].map((x) => +x.value), holidays: $("#g-hol").value.split(/[\s,;]+/).filter(Boolean)}}, "PATCH");
    $("#d-set").close(); await refresh(); toast("Pengaturan disimpan");
  } catch (err) { $("#g-msg").textContent = err.message; }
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
$("#new-tl").addEventListener("click", async () => { const n = prompt("Nama timeline"); if (!n) return; try { const r = await api("/api/timelines", {name: n}); location.hash = `#/t/${r.id}`; } catch (err) { toast(err.message, true); } });
$("#import").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try { const r = await api("/api/import", JSON.parse(await f.text())); toast(`${r.timelines.length} timeline diimpor`); openList(); } catch (err) { toast(err.message, true); }
});
$("#back").addEventListener("click", () => { location.hash = "#/"; });
for (const id of ["state", "label"]) $("#" + id).addEventListener("change", render);
$("#scale").addEventListener("change", () => { render(); toToday(); });
$("#q").addEventListener("input", render);
$("#today").addEventListener("click", toToday);
$("#expand").addEventListener("click", () => { S.fold.clear(); render(); });
$("#collapse").addEventListener("click", () => { S.tasks.filter((t) => t.parent).forEach((t) => S.fold.add(t.id)); render(); });
$("#gantt").addEventListener("click", gridClick);
$("#gantt").addEventListener("change", gridChange);
$("#add").addEventListener("click", () => openTask(null, false));
$("#addm").addEventListener("click", () => openTask(null, true));
$("#t-save").addEventListener("click", saveTask);
$("#t-cancel").addEventListener("click", closeTask);
$("#d-task").addEventListener("cancel", () => { S.focus = null; sendFocus(); });
$("#t-del").addEventListener("click", () => taskAction("del"));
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
$("#set-btn").addEventListener("click", openSettings);
$("#g-save").addEventListener("click", saveSettings);
$("#g-cancel").addEventListener("click", () => $("#d-set").close());
$("#g-archive").addEventListener("click", async () => { if (!confirm("Arsipkan timeline ini untuk semua anggota? Data tidak dihapus.")) return; try { await api(`/api/timelines/${S.tl.id}/archive`, {}); $("#d-set").close(); location.hash = "#/"; } catch (err) { $("#g-msg").textContent = err.message; } });
$("#audit-btn").addEventListener("click", openAudit);
$("#a-close").addEventListener("click", () => $("#d-audit").close());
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
window.addEventListener("hashchange", route);
route();
})();
