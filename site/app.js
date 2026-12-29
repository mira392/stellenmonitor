"use strict";

const NEW_DAYS = 3;
const FIT_RANK = { hoch: 3, mittel: 2, niedrig: 1 };
const APP_KEY = "bewerbungsstatus.v1";
const $ = (id) => document.getElementById(id);

let JOBS = [];
let SYNONYME = {}; // Rolle -> Wortstämme gleichwertiger Titel (config/synonyme.yml)
let RADIUS = 150; // wird beim Laden aus data/jobs.json überschrieben
let sort = { key: "default", dir: -1 };
let appStatus = {};
try { appStatus = JSON.parse(localStorage.getItem(APP_KEY) || "{}"); } catch { appStatus = {}; }

function el(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v);
  }
  for (const c of children) if (c) e.append(c);
  return e;
}
const badge = (cls, text, title) => el("span", { class: "badge " + cls, text, ...(title ? { title } : {}) });
const fmtDate = (iso) => iso ? new Date(iso + "T00:00:00").toLocaleDateString("de-DE") : "";
const safeUrl = (u) => { try { const p = new URL(u); return /^https?:$/.test(p.protocol) ? p.href : "#"; } catch { return "#"; } };
const daysAgo = (iso) => Math.floor((Date.now() - new Date(iso + "T00:00:00").getTime()) / 864e5);
const isNew = (j) => !j.baseline && j.status === "offen" && daysAgo(j.first_seen) < NEW_DAYS;

// Zerlegt die Eingabe in Stellentitel (mit den Rollen, zu denen er gehört) und übrige Wörter wie Ort oder Firma
function parseQuery() {
  const q = $("f-q").value.trim().toLowerCase().replace(/\s+/g, " ");
  if (!q || !$("f-syn").checked) return { q, roles: [], rest: [] };
  let stem = "";
  for (const s of Object.values(SYNONYME).flat()) if (q.includes(s) && s.length > stem.length) stem = s;
  if (!stem) return { q, roles: [], rest: [] };
  const at = q.indexOf(stem);
  const start = q.lastIndexOf(" ", at) + 1;
  const space = q.indexOf(" ", at + stem.length);
  const end = space < 0 ? q.length : space;
  return {
    q,
    roles: Object.keys(SYNONYME).filter((r) => SYNONYME[r].includes(stem)),
    rest: (q.slice(0, start) + q.slice(end)).split(" ").filter(Boolean),
  };
}

function matchesQuery(j, { q, roles, rest }) {
  const text = `${j.title} ${j.company} ${j.location}`.toLowerCase();
  if (!q || text.includes(q)) return true;
  return roles.some((r) => (j.rollen || []).includes(r)) && rest.every((w) => text.includes(w));
}

function matches(j, query) {
  if (!matchesQuery(j, query)) return false;
  const co = $("f-company").value; if (co && j.company !== co) return false;
  const st = $("f-status").value; if (st && j.status !== st) return false;
  const fit = $("f-fit").value;
  if (fit === "hm" ? j.fit === "niedrig" : fit && j.fit !== fit) return false;
  const loc = $("f-loc").value;
  if (loc === "1" && j.loc_tier !== 1) return false;
  if (loc === "2" && j.loc_tier !== 2) return false;
  if (loc === "12" && j.loc_tier === 0) return false;
  if (loc === "remote" && !j.remote) return false;
  if (loc === "unknown" && j.loc_known) return false;
  const app = $("f-app").value, mine = appStatus[j.id] || "";
  if (app === "none" ? mine : app && mine !== app) return false;
  if ($("f-new").checked && !isNew(j)) return false;
  return true;
}

// Standard: Ortsstufe, dann Passung, dann neueste zuerst
const locRank = (j) => (j.loc_tier === 1 ? 3 : j.loc_tier === 2 ? 2 : 1);
function compare(a, b) {
  const k = sort.key;
  let r;
  if (k === "default") r = locRank(a) - locRank(b) || FIT_RANK[a.fit] - FIT_RANK[b.fit] || a.first_seen.localeCompare(b.first_seen);
  else if (k === "fit") r = FIT_RANK[a.fit] - FIT_RANK[b.fit] || a.score - b.score;
  else r = String(a[k] || "").localeCompare(String(b[k] || ""), "de");
  return r * sort.dir;
}

function render() {
  const query = parseQuery();
  const rows = JOBS.filter((j) => matches(j, query)).sort(compare);
  $("syn-info").hidden = !query.roles.length;
  $("syn-info").textContent = `Ähnliche Titel eingeschlossen: ${query.roles.join(", ")}`;
  const open = JOBS.filter((j) => j.status === "offen").length;
  $("count").textContent = `${rows.length} Treffer · ${open} offene Stellen insgesamt · ${JOBS.filter(isNew).length} neu`;
  const tbody = $("jobs").tBodies[0];
  tbody.replaceChildren();
  for (const j of rows) {
    const tr = el("tr", { class: (isNew(j) ? "new " : "") + (j.status === "geschlossen" ? "closed" : "") });
    const t = el("td", { class: "title" });
    if (isNew(j)) t.append(badge("b-new", "NEU"));
    if (j.old) t.append(badge("b-misc", "älter als 2 Monate", j.posted ? "veröffentlicht am " + fmtDate(j.posted) : "erstmals gefunden am " + fmtDate(j.first_seen)));
    t.append(el("a", { href: safeUrl(j.url), target: "_blank", rel: "noopener noreferrer", text: j.title }));
    if (j.status === "geschlossen") t.append(badge("b-misc", "geschlossen " + fmtDate(j.closed_at)));

    const loc = el("td");
    loc.append(el("span", { text: j.location || "" }));
    loc.append(document.createElement("br"));
    if (j.loc_tier === 1) loc.append(badge("b-t1", `≤ ${RADIUS} km Bamberg${j.distance_km != null ? " (" + j.distance_km + " km)" : ""}`));
    else if (j.loc_tier === 2) loc.append(badge("b-t2", "Wunschstadt"));
    if (j.remote) loc.append(badge("b-misc", "Remote"));
    if (!j.loc_known) loc.append(badge("b-misc", "Ort unbekannt"));

    const fit = el("td");
    fit.append(badge("b-" + j.fit, j.fit, (j.hits || []).join(", ") || "keine Stichwörter"));

    const pay = el("td");
    if (j.gehalt) {
      const own = j.gehalt.art === "anzeige";
      pay.append(el("span", { text: (own ? "" : "ca. ") + j.gehalt.text, title: "Quelle: " + j.gehalt.quelle }));
      pay.append(document.createElement("br"), badge("b-misc", own ? "laut Anzeige" : "geschätzt"));
    }

    const sel = el("select", { "aria-label": "Bewerbungsstatus" });
    for (const [v, l] of [["", "–"], ["gemerkt", "gemerkt"], ["beworben", "beworben"], ["abgelehnt", "abgelehnt"]])
      sel.append(el("option", { value: v, text: l }));
    sel.value = appStatus[j.id] || "";
    sel.addEventListener("change", () => {
      if (sel.value) appStatus[j.id] = sel.value; else delete appStatus[j.id];
      try { localStorage.setItem(APP_KEY, JSON.stringify(appStatus)); } catch {}
      if ($("f-app").value) render();
    });

    tr.append(t, el("td", { text: j.company }), loc, fit, pay, el("td", { text: fmtDate(j.first_seen) }), el("td", {}, sel));
    tbody.append(tr);
  }
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.classList.remove("sorted-asc", "sorted-desc");
    if (th.dataset.sort === sort.key) th.classList.add(sort.dir === 1 ? "sorted-asc" : "sorted-desc");
  });
}

function renderStatus(status) {
  const tbody = $("status-table").tBodies[0];
  tbody.replaceChildren();
  const unresolved = Object.keys((status._meta || {}).unresolved_locations || {});
  $("unresolved").hidden = unresolved.length === 0;
  $("unresolved").textContent = unresolved.length
    ? "Orte ohne Koordinaten (in config/locations.yml ergänzen, damit der Umkreis stimmt): " + unresolved.join("; ")
    : "";
  for (const [name, s] of Object.entries(status).filter(([k]) => k !== "_meta").sort()) {
    const msg = s.error || s.warning || "";
    const last = s.last_success ? new Date(s.last_success).toLocaleString("de-DE") : "nie";
    tbody.append(el("tr", {}, el("td", { text: name }), el("td", { text: last }),
      el("td", { text: s.method || "" }), el("td", { text: s.count ?? "" }),
      el("td", { class: msg ? "err" : "", text: msg })));
  }
}

async function load() {
  try {
    const [jr, sr] = await Promise.all([fetch("data/jobs.json", { cache: "no-cache" }), fetch("data/status.json", { cache: "no-cache" })]);
    const data = await jr.json();
    const status = sr.ok ? await sr.json() : {};
    JOBS = data.jobs;
    SYNONYME = data.synonyme || {};
    if (data.radius_km) {
      RADIUS = data.radius_km;
      $("f-loc").querySelector("option[value='1']").textContent = `Umkreis Bamberg (≤ ${RADIUS} km)`;
    }
    const gen = new Date(data.generated_at);
    $("meta").textContent = `Stand: ${gen.toLocaleString("de-DE")}`;
    if (Date.now() - gen.getTime() > 36 * 36e5) {
      $("stale").hidden = false;
      $("stale").textContent = "Achtung: Die Daten sind älter als 36 Stunden. Prüfe den GitHub-Actions-Lauf.";
    }
    const companies = [...new Set(JOBS.map((j) => j.company))].sort((a, b) => a.localeCompare(b, "de"));
    for (const c of companies) $("f-company").append(el("option", { value: c, text: c }));
    renderStatus(status);
  } catch (e) {
    $("meta").textContent = "Daten konnten nicht geladen werden.";
  }
  render();
}

document.querySelectorAll(".filters input, .filters select").forEach((i) => i.addEventListener("input", render));
$("f-reset").addEventListener("click", () => {
  document.querySelectorAll(".filters input[type=search]").forEach((i) => (i.value = ""));
  document.querySelectorAll(".filters select").forEach((s) => (s.selectedIndex = 0));
  $("f-new").checked = false; $("f-syn").checked = true; sort = { key: "default", dir: -1 }; render();
});
document.querySelectorAll("th[data-sort]").forEach((th) =>
  th.addEventListener("click", () => {
    const k = th.dataset.sort;
    sort = sort.key === k ? { key: k, dir: -sort.dir } : { key: k, dir: k === "first_seen" || k === "fit" ? -1 : 1 };
    render();
  }));
load();
