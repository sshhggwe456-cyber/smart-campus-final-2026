"use strict";
const $ = (s, r = document) => r.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const COLORS = { Low: "#1f9d55", Medium: "#e0a100", High: "#d64545" };
const TYPE_COL = { classroom: "#0b5d3b", parking: "#c99a1b", cafeteria: "#d64545", library: "#2b7bb9", crowd: "#7a4fb5" };
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const ICONS = {
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  door: "M6 21V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17M3 21h18M14 12h.01",
  car: "M5 17h14M3 13l2-6h14l2 6v5h-3v-2H6v2H3zM7 13h.01M17 13h.01",
  cup: "M4 8h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM17 9h2a2 2 0 0 1 0 5h-2M7 3v2M11 3v2",
  book: "M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19V5M9 7h6",
  users: "M16 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2M9.5 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M21 20v-2a4 4 0 0 0-3-3.8M16 3.2a3.5 3.5 0 0 1 0 6.6",
  brain: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V4a3 3 0 0 0-3 0M15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 2",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10",
  sliders: "M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M13 4v4M9 10v4M17 16v4",
  chart: "M4 20V4M4 20h16M8 16v-5M13 16V8M18 16v-9",
  clock: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18", alert: "M12 9v4M12 17h.01M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0",
  check: "M5 12l5 5 9-10"
};
const ic = n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[n] || ""}"/></svg>`;
const PAGES = [
  ["dashboard", "Dashboard", "grid"], ["classrooms", "Smart Classrooms", "door"], ["parking", "Smart Parking", "car"],
  ["cafeteria", "Cafeteria Monitoring", "cup"], ["library", "Smart Library", "book"], ["crowd", "Crowd Monitoring", "users"],
  ["prediction", "AI Prediction", "brain"], ["recommendations", "Smart Recommendations", "bulb"],
  ["simulation", "Simulation Control", "sliders"], ["reports", "Reports & Analytics", "chart"]];

let csrf = null, admin = null, timer = null, token = 0;

/* ---------- API ---------- */
async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers["Content-Type"] = "application/json"; }
  if (o.method === "POST" && csrf) o.headers["X-CSRF-Token"] = csrf;
  let r;
  try { r = await fetch(path, o); } catch (e) { throw new Error("Cannot reach the server. Is it running?"); }
  let d = {}; try { d = await r.json(); } catch (e) { }
  if (!r.ok) { const er = new Error(d.error || `Request failed (${r.status})`); er.status = r.status; throw er; }
  return d;
}
function toast(msg, err) {
  const t = document.createElement("div"); t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), 4200);
}
const loading = () => `<div class="state"><div class="spin"></div>Loading data…</div>`;
const errBox = (m) => `<div class="state card" id="errbox"><h3>⚠ Something went wrong</h3><p>${esc(m)}</p><button onclick="route()">Retry</button></div>`;
const empty = (m) => `<div class="state">${esc(m)}</div>`;

/* ---------- small UI parts ---------- */
const badge = (t, c) => `<span class="badge ${esc(c || t)}">${esc(t)}</span>`;
const bar = (pct, lvl) => `<div class="bar" role="progressbar" aria-valuenow="${pct}"><i class="${lvl}-c" style="width:${Math.min(100, pct)}%"></i></div>`;
const kpi = (icn, v, l, s) => `<div class="card kpi"><div class="ic">${ic(icn)}</div><div><div class="v">${v}</div><div class="l">${l}</div>${s ? `<div class="s">${s}</div>` : ""}</div></div>`;
const lv = p => p < 40 ? "Low" : p < 75 ? "Medium" : "High";

function barChart(items, { max = 100, h = 26 } = {}) {
  const W = 640, L = 150, H = items.length * (h + 8) + 20;
  const rows = items.map((it, i) => {
    const y = 6 + i * (h + 8), w = Math.max(2, (W - L - 60) * Math.min(it.value, max) / max), col = it.color || COLORS[it.level] || "#0b5d3b";
    return `<text x="${L - 8}" y="${y + h / 2 + 4}" text-anchor="end">${esc(it.label)}</text><rect x="${L}" y="${y}" width="${w}" height="${h}" rx="6" fill="${col}" data-tip="${esc(it.label)}: ${it.value}${it.unit ?? "%"}"/><text x="${L + w + 6}" y="${y + h / 2 + 4}">${it.value}${it.unit ?? "%"}</text>`;
  }).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${rows}</svg>`;
}
function lineChart(labels, series, { max = 100, th = 75 } = {}) {
  const W = 640, H = 250, L = 38, R = 14, T = 12, B = 30, iw = W - L - R, ih = H - T - B;
  const x = i => L + (labels.length === 1 ? iw / 2 : iw * i / (labels.length - 1)), y = v => T + ih * (1 - Math.min(v, max) / max);
  let g = [0, 25, 50, 75, 100].map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#e3ece6"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("");
  if (th) g += `<line x1="${L}" x2="${W - R}" y1="${y(th)}" y2="${y(th)}" stroke="#e0a100" stroke-dasharray="5 4"/>`;
  const step = Math.ceil(labels.length / 8);
  g += labels.map((l, i) => i % step === 0 ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(l)}</text>` : "").join("");
  const lines = series.map(s => {
    const pts = s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    return `<polyline points="${pts}" fill="none" stroke="${s.color}" stroke-width="3" stroke-linejoin="round"/>` +
      s.values.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="5" fill="${s.color}" stroke="#fff" stroke-width="2" data-tip="${esc(s.name)} · ${esc(labels[i])}: ${v}%"/>`).join("");
  }).join("");
  const leg = series.length > 1 ? `<div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>` : "";
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${g}${lines}</svg>${leg}`;
}
function groupedBars(labels, series) {
  const W = 640, H = 240, L = 38, T = 12, B = 30, iw = W - L - 10, ih = H - T - B, gw = iw / labels.length, bw = Math.min(26, (gw - 8) / series.length);
  let g = [0, 25, 50, 75, 100].map(v => { const yy = T + ih * (1 - v / 100); return `<line x1="${L}" x2="${W - 10}" y1="${yy}" y2="${yy}" stroke="#e3ece6"/><text x="${L - 6}" y="${yy + 4}" text-anchor="end">${v}</text>`; }).join("");
  labels.forEach((lb, i) => {
    g += `<text x="${L + gw * i + gw / 2}" y="${H - 8}" text-anchor="middle">${esc(lb)}</text>`;
    series.forEach((s, k) => { const v = s.values[i] ?? 0, hh = ih * v / 100; g += `<rect x="${L + gw * i + (gw - bw * series.length) / 2 + k * bw}" y="${T + ih - hh}" width="${bw - 2}" height="${hh}" rx="4" fill="${s.color}" data-tip="${esc(s.name)} · ${esc(lb)}: ${v}%"/>`; });
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}">${g}</svg><div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>`;
}
const recHtml = r => `<div class="rec ${esc(r.severity)}"><div>${badge(r.severity)}</div><div><b>${esc(r.facility || "Campus")}</b><p>${esc(r.message)}</p></div></div>`;
const fmtTimes = L => L.map(p => `<span class="pill">${esc(p.day ? p.day.split(" ")[0].slice(0, 3) + " " : "")}${esc(p.label)} · ${p.pct}%</span>`).join("");

/* ---------- pages ---------- */
const VIEW = {
  async dashboard() {
    const d = await api("/api/dashboard"); setUpd(d.last_update);
    return `<div class="grid g4">
      ${kpi("door", `${d.classrooms.available}<small> / ${d.classrooms.total}</small>`, "Classrooms available", `${d.classrooms.reserved} reserved`)}
      ${kpi("car", d.parking.avg_pct + "%", "Avg parking occupancy", `${d.parking.free} of ${d.parking.capacity} spaces free`)}
      ${kpi("cup", d.cafeteria.level, "Cafeteria crowd level", d.cafeteria.avg_pct + "% occupied")}
      ${kpi("book", d.library.level, "Library crowd level", d.library.avg_pct + "% occupied")}
      ${kpi("check", d.facilities_available, "Facilities available", `of ${d.facilities_total} monitored`)}
      ${kpi("alert", d.facilities_crowded, "Facilities crowded", "occupancy ≥ 75%")}
      ${kpi("users", esc(d.busiest_zones[0].name), "Most crowded area", d.busiest_zones[0].pct + "%")}
      ${kpi("clock", esc((d.last_update || "").slice(11)), "Last data update", esc((d.last_update || "").slice(0, 10)))}
    </div>
    <div class="grid g2" style="margin-top:18px">
      <div class="card"><h2>Current facility occupancy</h2>${barChart(d.chart.map(c => ({ label: c.name, value: c.pct, level: c.level })))}</div>
      <div class="grid">
        <div class="card"><h2>Top crowded areas</h2>${d.busiest_zones.map(z => `<div class="row" style="padding:6px 0"><span>${esc(z.name)}</span>${badge(z.level)} <b>${z.pct}%</b></div>`).join("")}</div>
        <div class="card"><h2>Forecast: average campus occupancy today</h2>${lineChart(d.trend.map(t => t.label), [{ name: "KNN forecast", values: d.trend.map(t => t.pct), color: "#0b5d3b" }])}</div>
      </div>
    </div>
    <div class="card" style="margin-top:18px"><h2>Latest alerts & smart recommendations</h2>${d.recommendations.map(recHtml).join("")}</div>`;
  },

  async classrooms(root) {
    root.innerHTML = `<div class="card"><div class="inline"><div><label>Search room / building</label><input id="q" placeholder="e.g. 101 or Science"></div>
      <div><label>Status</label><select id="st"><option value="">All</option><option>Available</option><option>Reserved</option></select></div></div></div><div id="list" style="margin-top:18px"></div>`;
    const load = async () => {
      const d = await api(`/api/classrooms?q=${encodeURIComponent($("#q").value)}&status=${$("#st").value}`);
      $("#list").innerHTML = d.rooms.length ? `<div class="card tw"><table><thead><tr><th>Room</th><th>Building</th><th>Capacity</th><th>Status</th><th>Reservation</th><th>Expected</th><th>Alternatives</th></tr></thead><tbody>${d.rooms.map(r => `<tr><td><b>${esc(r.name)}</b></td><td>${esc(r.building)}</td><td>${r.capacity}</td><td>${badge(r.res_status)}</td><td>${r.res_status === "Reserved" ? esc(r.start_time) + " – " + esc(r.end_time) : "—"}</td><td>${r.expected_students || "—"}</td><td>${r.alternatives.length ? r.alternatives.map(a => `<span class="pill">${esc(a.name)} (${a.capacity})</span>`).join("") : "—"}</td></tr>`).join("")}</tbody></table></div>` : empty("No classrooms match your filters.");
    };
    $("#q").oninput = () => load().catch(e => toast(e.message, true)); $("#st").onchange = $("#q").oninput;
    await load(); root._refresh = load;
    return null;
  },

  async parking() { return facilityCards("parking", "spaces", (f, all) => {
    if (f.pct < 75) return "";
    const o = all.filter(x => x.id !== f.id && x.pct < f.pct && x.available > 0).sort((a, b) => a.pct - b.pct)[0];
    return o ? `<div class="note">Suggested alternative: <b>${esc(o.name)}</b> — ${o.available} spaces free (${o.pct}%).</div>` : `<div class="note">No less-crowded alternative lot is available.</div>`;
  }); },
  async cafeteria() { return facilityCards("cafeteria", "people", () => ""); },
  async library() { return facilityCards("library", "seats", () => ""); },

  async crowd() {
    const d = await api("/api/crowd"), it = d.items; setUpd(it[0].updated_at);
    const pos = { "CD-COMP": [30, 30, 210, 120], "CD-CORR": [270, 30, 330, 70], "CD-LIB": [30, 180, 210, 110], "CD-CAF": [270, 120, 160, 120], "CD-ENT": [450, 120, 150, 120] };
    const map = it.map(f => { const [x, y, w, h] = pos[f.code] || [0, 0, 100, 60]; return `<g class="zone"><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="14" fill="${COLORS[f.level]}" fill-opacity=".85" stroke="#fff" stroke-width="3" data-tip="${esc(f.name)}: ${f.occupied}/${f.capacity} (${f.pct}%) – ${f.level}"/><text x="${x + w / 2}" y="${y + h / 2 - 4}" text-anchor="middle" style="fill:#fff;font-size:15px;font-weight:700">${esc(f.name)}</text><text x="${x + w / 2}" y="${y + h / 2 + 16}" text-anchor="middle" style="fill:#fff;font-size:14px">${f.pct}% · ${f.level}</text></g>`; }).join("");
    const alerts = it.filter(f => f.pct >= 75);
    return `<div class="grid g2"><div class="card"><h2>Virtual campus map (schematic)</h2><svg class="chart" viewBox="0 0 640 310"><rect width="640" height="310" rx="16" fill="#eef5f0"/>${map}</svg>
      <div class="legend"><span><i style="background:#1f9d55"></i>Low &lt;40%</span><span><i style="background:#e0a100"></i>Medium 40–74%</span><span><i style="background:#d64545"></i>High ≥75%</span></div>
      <div class="note">This is a schematic illustration, not a geographic map of the University of Tabuk. Zone positions are illustrative.</div></div>
      <div class="grid"><div class="card"><h2>Overcrowding alerts</h2>${alerts.length ? alerts.map(f => `<div class="rec critical"><div>${badge("critical")}</div><div><b>${esc(f.name)}</b><p>Occupancy limit exceeded: ${f.occupied}/${f.capacity} (${f.pct}%).</p></div></div>`).join("") : empty("No area exceeds the occupancy threshold.")}</div>
      <div class="card tw"><h2>Zone details</h2><table><thead><tr><th>Area</th><th>People</th><th>Capacity</th><th>Occupancy</th><th>Level</th></tr></thead><tbody>${it.map(f => `<tr><td>${esc(f.name)}</td><td>${f.occupied}</td><td>${f.capacity}</td><td>${f.pct}%</td><td>${badge(f.level)}</td></tr>`).join("")}</tbody></table></div></div></div>`;
  },

  async prediction(root) {
    const m = await api("/api/model"), r = m.report, now = new Date();
    root.innerHTML = `<div class="card"><h2>Forecast a facility</h2><div class="inline">
      <div><label>Facility</label><select id="pf">${m.facilities.map(f => `<option value="${f.id}">${esc(f.name)} (${esc(f.type)})</option>`).join("")}</select></div>
      <div><label>Day</label><select id="pd">${DAYS.map((d, i) => `<option value="${i}" ${i === (now.getDay() + 6) % 7 ? "selected" : ""}>${d}</option>`).join("")}</select></div>
      <div><label>Time (07:00 – 21:00 supported)</label><select id="ph">${Array.from({ length: m.hours[1] - m.hours[0] + 1 }, (_, i) => m.hours[0] + i).map(h => `<option value="${h}" ${h === Math.min(21, Math.max(7, now.getHours())) ? "selected" : ""}>${String(h).padStart(2, "0")}:00</option>`).join("")}</select></div>
      <div><button id="go">Predict</button></div></div></div><div id="out" style="margin-top:18px"></div>
      <div class="grid g2" style="margin-top:18px"><div class="card"><h2>AI model information</h2><table>
        <tr><th>Algorithm</th><td>${esc(r.algorithm)}</td></tr><tr><th>K / Features</th><td>K = ${r.k} · ${esc(r.features.join(", "))}</td></tr>
        <tr><th>Preprocessing</th><td>${esc(r.preprocessing)}</td></tr><tr><th>Train / Holdout</th><td>${r.training_observations} / ${r.holdout_observations} observations</td></tr>
        <tr><th>Split</th><td>${esc(r.holdout_split)}</td></tr><tr><th>Selection</th><td>${esc(r.feature_selection_note)}</td></tr><tr><th>Trained</th><td>${esc(r.trained_at)}</td></tr></table></div>
      <div class="card"><h2>Evaluation on independent holdout</h2><div class="stats"><div><b>${r.mae}</b><span>KNN MAE (pp)</span></div><div><b>${r.rmse}</b><span>KNN RMSE (pp)</span></div><div><b>${r.improvement_vs_facility_mean_pct}%</b><span>MAE reduction vs baseline</span></div></div>
      <table><thead><tr><th>Model</th><th>MAE</th><th>RMSE</th></tr></thead><tbody><tr><td><b>KNN (k=${r.k})</b></td><td>${r.mae}</td><td>${r.rmse}</td></tr>
      <tr><td>Baseline: facility mean</td><td>${r.baseline_facility_mean.mae}</td><td>${r.baseline_facility_mean.rmse}</td></tr><tr><td>Baseline: facility-hour mean</td><td>${r.baseline_hour_mean.mae}</td><td>${r.baseline_hour_mean.rmse}</td></tr></tbody></table>
      <div class="note">${esc(r.disclaimer)} Errors are in percentage points of capacity.</div></div></div>`;
    const run = async () => {
      $("#out").innerHTML = loading();
      try {
        const p = await api(`/api/predict?facility_id=${$("#pf").value}&dow=${$("#pd").value}&hour=${$("#ph").value}`), pt = p.point;
        $("#out").innerHTML = `<div class="grid g2"><div class="card"><h2>${esc(p.facility.name)} · ${esc(p.day)} ${esc(pt.label)}</h2><div class="big">${pt.pct}%</div>${badge(pt.level)}${bar(pt.pct, pt.level)}
          <p class="mut">Current simulated occupancy: ${p.facility.current_pct}%${p.live_adjusted ? " · near-term forecast is adjusted to the current simulated value" : ""}</p>
          <h3>Best times to visit</h3>${fmtTimes(p.best_times)}<h3 style="margin-top:12px">Expected peak</h3>${fmtTimes(p.peak_times)}</div>
          <div class="card"><h2>Predicted occupancy through the day</h2>${lineChart(p.curve.map(c => c.label), [{ name: "KNN prediction", values: p.curve.map(c => c.pct), color: "#0b5d3b" }])}</div></div>`;
      } catch (e) { $("#out").innerHTML = errBox(e.message); }
    };
    $("#go").onclick = run; ["pf", "pd", "ph"].forEach(i => $("#" + i).onchange = run); await run();
    return null;
  },

  async recommendations() {
    const d = await api("/api/recommendations");
    return `<div class="card"><div class="row"><h2>Smart recommendations</h2><span class="mut">Generated ${esc(d.generated_at)} from live simulated data + KNN forecasts</span></div>${d.items.map(r => `<div class="rec ${esc(r.severity)}"><div>${badge(r.severity)}</div><div><b>${esc(r.facility || "Campus")}</b> <span class="pill">${esc(r.kind)}</span><p>${esc(r.message)}</p>${r.alternative ? `<p class="mut">Alternative: <b>${esc(r.alternative)}</b></p>` : ""}</div></div>`).join("")}</div>`;
  },

  async simulation(root) {
    const me = await api("/api/auth/me"); csrf = me.csrf; admin = me.authenticated ? me.username : null; whoUpdate();
    if (!admin) {
      return `<div class="card" style="max-width:460px;margin:auto"><h2>Administrator sign in</h2><p class="mut">Sign in to modify the simulation. Visitors can view all other pages.</p>
      <form class="form" id="lf" autocomplete="on"><label for="u">Username</label><input id="u" name="username" autocomplete="username" required><label for="pw">Password</label><input id="pw" name="password" type="password" autocomplete="current-password" required>
      <div id="lerr" class="note" style="display:none;background:#fde3e3;border-color:#f3b5b5;color:#a12626"></div><button type="submit" id="lb" style="margin-top:12px">Sign in</button></form></div>`;
    }
    const m = await api("/api/model"), logs = await api("/api/admin/logs"), cr = await api("/api/classrooms");
    const fac = m.facilities, caps = {};
    const loadCaps = async () => { const a = await Promise.all(["parking", "cafeteria", "library", "crowd"].map(t => api("/api/" + t))); const c2 = await api("/api/classrooms"); [...c2.rooms, ...a.flatMap(x => x.items)].forEach(f => caps[f.id] = f); };
    await loadCaps();
    root.innerHTML = `<div class="row" style="margin-bottom:14px"><span>Signed in as <b>${esc(admin)}</b></span><button class="sec" id="lo">Sign out</button></div>
     <div class="grid g2"><div class="card"><h2>Edit occupancy</h2><div class="form"><label>Facility</label><select id="sf">${fac.map(f => `<option value="${f.id}">${esc(f.name)} (${esc(f.type)})</option>`).join("")}</select>
       <label>Current occupancy (people / vehicles / seats)</label><input id="so" type="number" min="0" step="1"><div class="mut" id="cap"></div><button id="sv" style="margin-top:8px">Save occupancy</button></div></div>
      <div class="card"><h2>Classroom reservation</h2><div class="form"><label>Classroom</label><select id="rf">${cr.rooms.map(f => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}</select>
       <label>Status</label><select id="rs"><option>Available</option><option>Reserved</option></select><div class="inline"><div><label>Start</label><input id="r1" type="time" value="08:00"></div><div><label>End</label><input id="r2" type="time" value="10:00"></div></div>
       <label>Expected students</label><input id="re" type="number" min="0" step="1" value="0"><button id="rv" style="margin-top:8px">Save reservation</button></div></div>
      <div class="card"><h2>Student density by category</h2><div class="form"><label>Category</label><select id="dt"><option>classroom</option><option>parking</option><option selected>cafeteria</option><option>library</option><option>crowd</option></select>
       <label>Occupancy: <b id="dpv">50</b>% of capacity</label><input id="dp" type="range" min="0" max="100" value="50"><button id="dv" style="margin-top:8px">Apply density</button></div></div>
      <div class="card"><h2>Scenarios</h2><p class="mut">Apply to all facilities. Changes are saved in SQLite and shown on every page.</p><div class="row" style="justify-content:flex-start"><button class="warn" id="sh">High-crowd scenario</button><button id="sl">Low-crowd scenario</button><button class="sec" id="sr">Reset to default</button></div></div></div>
     <div class="card tw" style="margin-top:18px"><h2>Activity log</h2><div id="logs"></div></div>`;
    const logTable = L => L.length ? `<table><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Details</th></tr></thead><tbody>${L.map(l => `<tr><td>${esc(l.ts)}</td><td>${esc(l.username)}</td><td>${esc(l.action)}</td><td>${esc(l.details)}</td></tr>`).join("")}</tbody></table>` : empty("No changes recorded yet.");
    $("#logs").innerHTML = logTable(logs.logs);
    const fill = () => { const f = caps[$("#sf").value]; $("#so").value = f.occupied; $("#cap").textContent = `Capacity: ${f.capacity} · allowed range 0–${f.capacity}`; $("#so").max = f.capacity; };
    $("#sf").onchange = fill; fill();
    const act = async (path, body, okMsg) => { try { await api(path, { method: "POST", body }); toast(okMsg); const l = await api("/api/admin/logs"); $("#logs").innerHTML = logTable(l.logs); await loadCaps(); fill(); } catch (e) { toast(e.message, true); if (e.status === 401) route(); } };
    $("#sv").onclick = () => act("/api/admin/occupancy", { facility_id: +$("#sf").value, occupied: $("#so").value }, "Occupancy saved");
    $("#rv").onclick = () => act("/api/admin/reservation", { facility_id: +$("#rf").value, status: $("#rs").value, start_time: $("#r1").value, end_time: $("#r2").value, expected_students: $("#re").value }, "Reservation saved");
    $("#dp").oninput = () => $("#dpv").textContent = $("#dp").value;
    $("#dv").onclick = () => act("/api/admin/density", { type: $("#dt").value, percent: +$("#dp").value }, "Density applied");
    $("#sh").onclick = () => act("/api/admin/scenario", { name: "high" }, "High-crowd scenario applied");
    $("#sl").onclick = () => act("/api/admin/scenario", { name: "low" }, "Low-crowd scenario applied");
    $("#sr").onclick = () => act("/api/admin/scenario", { name: "reset" }, "Data reset to default");
    $("#lo").onclick = async () => { await api("/api/auth/logout", { method: "POST" }); csrf = null; admin = null; whoUpdate(); toast("Signed out"); route(); };
    return null;
  },

  async reports(root) {
    root.innerHTML = `<div class="card"><div class="inline"><div><label>Facility type</label><select id="ft"><option value="">All facilities</option>${["classroom", "parking", "cafeteria", "library", "crowd"].map(t => `<option>${t}</option>`).join("")}</select></div>
      <div><label>Period</label><select id="fd"><option value="7">Last 7 days</option><option value="14">Last 14 days</option><option value="35" selected>Last 35 days</option></select></div>
      <div><a class="btn gold" id="csv" href="#">Export CSV</a></div></div></div><div id="rep" style="margin-top:18px"></div>`;
    const load = async () => {
      const t = $("#ft").value, d = $("#fd").value; $("#csv").href = `/api/reports.csv?type=${t}&days=${d}`;
      $("#rep").innerHTML = loading();
      try {
        const r = await api(`/api/reports?type=${t}&days=${d}`);
        if (r.empty) return $("#rep").innerHTML = empty("No historical data for this selection.");
        const types = Object.keys(r.type_avg), tbl = (L, cols) => `<div class="tw"><table><thead><tr>${cols.map(c => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>${L.map(x => `<tr>${cols.map(c => `<td>${c[1](x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
        const dates = r.timeseries.map(x => x.date.slice(5));
        const wk = r.by_week.slice().reverse();
        $("#rep").innerHTML = `<div class="grid g4">${kpi("car", (r.parking_avg || "–") + (r.parking_avg ? "%" : ""), "Avg parking occupancy", "selected period")}${kpi("chart", r.samples, "Historical records", "simulated hourly samples")}${kpi("alert", esc(r.most_crowded[0].name), "Most crowded facility", r.most_crowded[0].avg_pct + "% average")}${kpi("clock", esc(Object.values(r.peak_by_type)[0].hour), "Peak hour (" + esc(Object.keys(r.peak_by_type)[0]) + ")", "average over period")}</div>
        <div class="grid g2" style="margin-top:18px"><div class="card"><h2>Occupancy over time (daily average)</h2>${lineChart(dates, types.map(t => ({ name: t, values: r.timeseries.map(x => x[t] ?? 0), color: TYPE_COL[t] })), { th: 0 })}</div>
        <div class="card"><h2>Comparison by day of week</h2>${groupedBars((r.by_day[types[0]] || []).map(x => x.day), types.map(t => ({ name: t, values: (r.by_day[t] || []).map(x => x.pct), color: TYPE_COL[t] })))}</div>
        <div class="card"><h2>Weekly comparison</h2>${groupedBars(wk.map(w => w.week), types.map(t => ({ name: t, values: wk.map(w => w[t] ?? 0), color: TYPE_COL[t] })))}</div>
        <div class="card"><h2>Average by facility type</h2>${barChart(types.map(t => ({ label: t, value: r.type_avg[t], color: TYPE_COL[t] })))}</div>
        ${["cafeteria", "library"].filter(t => r.hourly[t]).map(t => `<div class="card"><h2>${t[0].toUpperCase() + t.slice(1)} peak hours</h2>${lineChart(r.hourly[t].map(x => x.hour), [{ name: t, values: r.hourly[t].map(x => x.pct), color: TYPE_COL[t] }])}<p class="mut">Peak: <b>${esc(r.peak_by_type[t].hour)}</b> (${r.peak_by_type[t].pct}%)</p></div>`).join("")}
        ${r.classrooms_most_used.length ? `<div class="card"><h2>Most used classrooms</h2>${tbl(r.classrooms_most_used, [["Room", x => esc(x.name)], ["Avg", x => x.avg_pct + "%"], ["Peak hour", x => esc(x.peak_hour)]])}<h2 style="margin-top:16px">Least used classrooms</h2>${tbl(r.classrooms_least_used, [["Room", x => esc(x.name)], ["Avg", x => x.avg_pct + "%"], ["Peak hour", x => esc(x.peak_hour)]])}</div>` : ""}
        <div class="card"><h2>Most crowded areas</h2>${tbl(r.most_crowded, [["Facility", x => esc(x.name)], ["Type", x => esc(x.type)], ["Avg", x => x.avg_pct + "%"], ["Max", x => x.max_pct + "%"]])}</div></div>
        <div class="card" style="margin-top:18px"><h2>Statistics per facility</h2>${tbl(r.facility_stats, [["Facility", x => esc(x.name)], ["Type", x => esc(x.type)], ["Avg %", x => x.avg_pct], ["Min %", x => x.min_pct], ["Max %", x => x.max_pct], ["Peak hour", x => esc(x.peak_hour)], ["Now %", x => x.current_pct]])}</div>
        <div class="note">All figures come from synthetic data stored in the SQLite database. They do not represent real University of Tabuk usage.</div>`;
      } catch (e) { $("#rep").innerHTML = errBox(e.message); }
    };
    $("#ft").onchange = load; $("#fd").onchange = load; await load(); return null;
  }
};

async function facilityCards(type, unit, extra) {
  const d = await api("/api/" + type), it = d.items; setUpd(it[0].updated_at);
  return `<div class="grid g3">${it.map(f => `<div class="card"><div class="row"><h2 style="margin:0">${esc(f.name)}</h2>${badge(f.level)}</div><div class="mut">${esc(f.zone)}</div>${bar(f.pct, f.level)}
    <div class="stats"><div><b>${f.capacity}</b><span>Capacity</span></div><div><b>${f.occupied}</b><span>Occupied</span></div><div><b>${f.available}</b><span>Available ${unit}</span></div></div>
    <div class="row"><b style="font-size:1.4rem">${f.pct}%</b><span class="mut">${f.next_hour ? `Next hour (${esc(f.next_hour.label)}): <b>${f.next_hour.pct}%</b> ${badge(f.next_hour.level)}` : "Outside operating hours"}</span></div>
    ${extra(f, it)}<h3 style="margin-top:12px">Forecast today</h3>${lineChart(f.forecast.map(p => p.label), [{ name: f.name, values: f.forecast.map(p => p.pct), color: COLORS[f.level] }])}
    <h3>Best times</h3>${fmtTimes(f.best_times)}<h3 style="margin-top:8px">Peak hours</h3>${fmtTimes(f.peak_hours)}</div>`).join("")}</div>`;
}

/* ---------- router ---------- */
function setUpd(ts) { $("#upd").textContent = ts ? "Updated " + ts : "–"; }
function whoUpdate() { const w = $("#who"); w.textContent = admin ? "Admin: " + admin : "Visitor"; }
const POLL = new Set(["dashboard", "classrooms", "parking", "cafeteria", "library", "crowd", "recommendations"]);
async function route() {
  clearInterval(timer); const my = ++token;
  const id = (location.hash.slice(1) || "dashboard"), pg = PAGES.find(p => p[0] === id) || PAGES[0];
  $("#title").textContent = pg[1]; document.title = pg[1] + " · Smart Campus";
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("on", a.dataset.id === pg[0]));
  const root = $("#view"); root.innerHTML = loading(); closeNav();
  const render = async (first) => {
    try {
      const html = await VIEW[pg[0]](root);
      if (my !== token) return;
      if (html !== null) root.innerHTML = html;
    } catch (e) { if (my === token && first) root.innerHTML = errBox(e.message); }
  };
  await render(true);
  if (pg[0] === "simulation" && $("#lf")) bindLogin();
  if (POLL.has(pg[0])) timer = setInterval(async () => {
    if (my !== token) return;
    if (root._refresh) { try { await root._refresh(); } catch (e) { } return; }
    try { const html = await VIEW[pg[0]](root); if (my === token && html !== null) root.innerHTML = html; } catch (e) { }
  }, 8000);
}
function bindLogin() {
  $("#lf").onsubmit = async ev => {
    ev.preventDefault(); const b = $("#lb"), er = $("#lerr"); b.disabled = true; er.style.display = "none";
    try {
      const r = await api("/api/auth/login", { method: "POST", body: { username: $("#u").value.trim(), password: $("#pw").value } });
      csrf = r.csrf; admin = r.username; whoUpdate(); toast("Signed in"); route();
    } catch (e) { er.textContent = e.message; er.style.display = "block"; b.disabled = false; }
  };
}
function closeNav() { $("#sidebar").classList.remove("open"); $("#overlay").classList.remove("show"); }
$("#nav").innerHTML = PAGES.map(p => `<a href="#${p[0]}" data-id="${p[0]}">${ic(p[2])}<span>${p[1]}</span></a>`).join("");
$("#burger").onclick = () => { $("#sidebar").classList.toggle("open"); $("#overlay").classList.toggle("show"); };
$("#overlay").onclick = closeNav;
const tip = $("#tip");
document.addEventListener("mousemove", e => { const t = e.target.closest && e.target.closest("[data-tip]"); if (t) { tip.textContent = t.getAttribute("data-tip"); tip.style.left = Math.min(innerWidth - 250, e.clientX + 14) + "px"; tip.style.top = e.clientY + 14 + "px"; tip.style.opacity = 1; } else tip.style.opacity = 0; });
window.addEventListener("hashchange", route);
api("/api/auth/me").then(m => { csrf = m.csrf; admin = m.authenticated ? m.username : null; whoUpdate(); }).catch(() => { }).finally(route);
