"use strict";

const $ = (id) => document.getElementById(id);

const PAD = (n) => String(n).padStart(2, "0");

const PANEL_TOKEN = new URLSearchParams(location.search).get("token") || "";

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

/* Parse Markdown links [label](url) into safe anchors, exactly like Todoist.
   Bare brackets survive as text; only explicit [text](http(s)|mailto) links
   become clickable. Input is escaped first so nothing else can inject HTML. */
function mdLinks(s) {
  return esc(s).replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+|mailto:[^\s)]+)\)/g,
    (_, text, url) =>
      `<a class="md-link" href="${url}" target="_blank" rel="noopener noreferrer">${text.trim()}</a>`
  );
}

const EXT_SVG = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7"/><path d="M8.5 7H17v8.5"/></svg>`;
const REFRESH_SVG = `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>`;

/* Owner identity for the avatar (overridable via ?name=First+Last). */
const OWNER = (() => {
  const raw = new URLSearchParams(location.search).get("name") || "Andrii Way";
  const parts = raw.trim().split(/\s+/).filter(Boolean);
  const initials = (
    parts.length >= 2 ? parts[0][0] + parts[1][0] : (parts[0] || "AW").slice(0, 2)
  ).toUpperCase();
  return { name: raw.trim(), first: parts[0] || "", initials };
})();

function clock(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return PAD(d.getHours()) + ":" + PAD(d.getMinutes());
}

function shortNum(n) {
  if (n == null || isNaN(n)) return "—";
  n = Number(n);
  if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
  if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
  return String(Math.round(n));
}

function fmtDur(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${PAD(h)}:${PAD(m)}:${PAD(s)}`;
}

/* Resets: pretty format when long — "6d 14h 30m" for >= 1 day, else HH:MM:SS. */
function fmtReset(sec) {
  sec = Math.max(0, Math.floor(sec));
  if (sec >= 86400) {
    const d = Math.floor(sec / 86400);
    const h = Math.floor((sec % 86400) / 3600);
    const m = Math.floor((sec % 3600) / 60);
    return `${d}d ${h}h ${m}m`;
  }
  return fmtDur(sec);
}

function relTime(iso) {
  if (!iso) return "—";
  const diff = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (diff < 5) return "just now";
  if (diff < 60) return Math.floor(diff) + "s ago";
  if (diff < 3600) return Math.floor(diff / 60) + "m ago";
  return Math.floor(diff / 3600) + "h ago";
}

function skeleton(rows = 5) {
  let out = "";
  for (let i = 0; i < rows; i++) {
    out += `<div class="skel-row"><div class="skel-line short"></div><div class="skel-line ${i % 2 ? "mid" : ""}"></div></div>`;
  }
  return `<div class="skel">${out}</div>`;
}

function empty(msg, glyph = "○") {
  return `<div class="empty"><div class="glyph">${glyph}</div><div>${esc(msg)}</div></div>`;
}

const NODATA_SVG = `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 18a5 5 0 1 1 .8-9.9 6 6 0 0 1 11.2 1.9A4 4 0 0 1 19 18H8z"/><path d="M4 4l16 16"/></svg>`;

function shortenReason(msg) {
  const m = String(msg || "");
  if (/not configured/i.test(m)) return "Source not configured";
  if (/not found|credentials|service account|key/i.test(m)) return "Credentials missing";
  if (/401|unauthorized|forbidden/i.test(m)) return "Authentication failed";
  if (/429|rate limit/i.test(m)) return "Rate limited — backing off";
  if (/404|endpoint/i.test(m)) return "Endpoint not found";
  if (/5\d\d|timeout|timed out|connection|network|unreachable/i.test(m)) return "Service unreachable";
  return m.length > 48 ? m.slice(0, 45) + "…" : m;
}

function unavailable(msg) {
  const reason = msg ? `<div class="nodata-reason">${esc(shortenReason(msg))}</div>` : "";
  return `<div class="nodata">
    <div class="nodata-mark">${NODATA_SVG}</div>
    <div class="nodata-title">No data right now</div>
    ${reason}
    <div class="nodata-sub">retrying shortly</div>
  </div>`;
}

/* ---------------- calendar ---------------- */
const CAL_WEEK_KEY = "bay.calWeek";
const CAL_WEEKDAYS = 7;
const CAL_DEFAULT_DAYS = 2;

function calExpanded() {
  try { return localStorage.getItem(CAL_WEEK_KEY) !== "0"; } catch { return true; }
}
function setCalExpanded(v) {
  try { localStorage.setItem(CAL_WEEK_KEY, v ? "1" : "0"); } catch { /* ignore */ }
}

function localDateKey(d) {
  return `${d.getFullYear()}-${PAD(d.getMonth() + 1)}-${PAD(d.getDate())}`;
}

function kyivParts(date, opts) {
  const fmt = new Intl.DateTimeFormat("en-US", { timeZone: "Europe/Kyiv", ...opts });
  const out = {};
  for (const p of fmt.formatToParts(date)) out[p.type] = out[p.type] || p.value;
  return out;
}

function updateCalDate() {
  const el = $("cal-date");
  if (!el) return;
  const p = kyivParts(new Date(), { weekday: "short", day: "2-digit", month: "short" });
  el.textContent = `${p.weekday}, ${p.day} ${p.month}`;
}

function renderEvent(ev, now) {
  const startMs = ev.start ? Date.parse(ev.start) : NaN;
  const endMs = ev.end ? Date.parse(ev.end) : NaN;
  const isNow = !ev.all_day && !isNaN(startMs) && !isNaN(endMs) && startMs <= now && now <= endMs;
  const color = ev.color || "var(--cal)";
  const startTime = ev.all_day
    ? `<span class="ev-allday">all day</span>`
    : clock(ev.start);
  const endCol = (!ev.all_day && ev.end) ? `<div class="ev-end">${clock(ev.end)}</div>` : "";
  const loc = ev.location ? `<div class="ev-loc">${esc(ev.location)}</div>` : "";
  const nowBadge = isNow ? `<span class="ev-now">now</span>` : "";
  const openLink = ev.html_link
    ? `<a class="ev-open" href="${esc(ev.html_link)}" target="_blank" rel="noopener noreferrer" title="Open in Google Calendar" aria-label="Open event">${EXT_SVG}</a>`
    : "";
  const busy = ev._busy ? " is-busy" : "";
  return `<div class="event${isNow ? " is-now" : ""}${busy}" style="--ev-color:${color}">
    <span class="ev-rail" aria-hidden="true"></span>
    <div class="ev-time">${startTime}</div>
    <div class="ev-body">
      <div class="ev-title">${mdLinks(ev.summary)}</div>
      ${loc}
    </div>
    ${endCol}
    <div class="ev-tail">${nowBadge}${openLink}</div>
  </div>`;
}

// compact event for the week-grid day cards
function renderCardEvent(ev, now) {
  const startMs = ev.start ? Date.parse(ev.start) : NaN;
  const endMs = ev.end ? Date.parse(ev.end) : NaN;
  const isNow = !ev.all_day && !isNaN(startMs) && !isNaN(endMs) && startMs <= now && now <= endMs;
  const color = ev.color || "var(--cal)";
  const time = ev.all_day
    ? "all day"
    : ev.end ? `${clock(ev.start)}<span class="cev-end">–${clock(ev.end)}</span>` : clock(ev.start);
  const busy = ev._busy ? " is-busy" : "";
  return `<div class="cev${isNow ? " is-now" : ""}${busy}" style="--ev-color:${color}">
    <span class="cev-rail" aria-hidden="true"></span>
    <span class="cev-time">${time}</span>
    <span class="cev-title">${mdLinks(ev.summary)}</span>
  </div>`;
}

function renderCalendar(data) {
  const body = $("calendar-body");
  if (!data) { body.innerHTML = skeleton(6); return; }
  if (!data.ok) { body.innerHTML = unavailable(data.error); return; }

  const events = data.events || [];
  const now = Date.now();

  const base = new Date();
  base.setHours(0, 0, 0, 0);
  const todayKey = localDateKey(base);
  const expanded = calExpanded();

  const byDate = {};
  for (const ev of events) {
    const k = ev.date || "";
    if (!k) continue;
    (byDate[k] = byDate[k] || []).push(ev);
  }

  const tomKey = localDateKey(new Date(base.getFullYear(), base.getMonth(), base.getDate() + 1));
  const nToday = (byDate[todayKey] || []).length;
  const nTomorrow = (byDate[tomKey] || []).length;
  const nRest = Math.max(0, events.length - nToday - nTomorrow);

  let cnt = "";
  if (!events.length) {
    cnt = "clear";
  } else {
    cnt = `${nToday} today`;
    if (nTomorrow) cnt += ` · ${nTomorrow} tomorrow`;
    if (nRest) cnt += ` · +${nRest} later`;
  }
  $("cal-count").textContent = cnt;

  const dowShort = new Intl.DateTimeFormat("en-US", { weekday: "short" });
  const numFmt = new Intl.DateTimeFormat("en-US", { day: "numeric" });
  const monFmt = new Intl.DateTimeFormat("en-US", { month: "short" });
  const dayAt = (i) => new Date(base.getFullYear(), base.getMonth(), base.getDate() + i);
  const dayLabel = (i, d) => (i === 0 ? "Today" : i === 1 ? "Tomorrow" : dowShort.format(d));
  const dateLabel = (d) => `${dowShort.format(d)} ${numFmt.format(d)} ${monFmt.format(d)}`;

  let inner;
  if (expanded) {
    // WEEK MODE — calendar-style grid of day cards
    let cards = "";
    for (let i = 0; i < CAL_WEEKDAYS; i++) {
      const d = dayAt(i);
      const key = localDateKey(d);
      const evs = byDate[key] || [];
      const isToday = key === todayKey;
      const evsHtml = evs.length
        ? evs.map((ev) => renderCardEvent(ev, now)).join("")
        : `<div class="cev-empty">—</div>`;
      cards += `<div class="wk-card${isToday ? " is-today" : ""}">
        <header class="wk-card-head">
          <span class="wk-card-dow">${dayLabel(i, d)}</span>
          <span class="wk-card-date">${numFmt.format(d)} ${monFmt.format(d)}</span>
          <span class="wk-card-count">${evs.length || ""}</span>
        </header>
        <div class="wk-card-events">${evsHtml}</div>
      </div>`;
    }
    inner = `<div class="cal-weekgrid">${cards}</div>`;
  } else {
    // AGENDA MODE — day-by-day list (today + every day with events)
    let agendaHtml = "";
    for (let i = 0; i < CAL_WEEKDAYS; i++) {
      const d = dayAt(i);
      const key = localDateKey(d);
      const evs = byDate[key] || [];
      const isToday = key === todayKey;
      // Always show Today; skip empty days otherwise.
      if (!evs.length && !isToday) continue;
      const evsHtml = evs.length
        ? evs.map((ev) => renderEvent(ev, now)).join("")
        : `<div class="ag-empty">nothing scheduled</div>`;
      agendaHtml += `<section class="ag-day${isToday ? " is-today" : ""}">
        <header class="ag-head">
          <span class="ag-label">${dayLabel(i, d)}</span>
          <span class="ag-date">${dateLabel(d)}</span>
          <span class="ag-count">${evs.length || ""}</span>
        </header>
        <div class="ag-events">${evsHtml}</div>
      </section>`;
    }
    inner = `<div class="cal-agenda">${agendaHtml}</div>`;
  }

  const foot = `<div class="cal-foot">
    <button id="cal-more" type="button" class="cal-more">
      ${expanded ? "Agenda" : "Week grid"}
    </button>
  </div>`;

  body.innerHTML = `<div class="cal">${inner}${foot}</div>`;

  const btn = $("cal-more");
  if (btn) {
    btn.addEventListener("click", () => {
      setCalExpanded(!calExpanded());
      if (lastData?.calendar) renderCalendar(lastData.calendar);
    });
  }
}

/* ---------------- todoist ---------------- */
function renderTask(t) {
  const rawPri = t.priority || 4;
  const dispPri = Math.max(1, Math.min(4, 5 - rawPri));
  const state = t.due_state || "";
  const dueTag = state === "overdue"
    ? `<span class="due-tag overdue">overdue</span>`
    : state === "today"
      ? `<span class="due-tag today">today</span>`
      : "";
  const openBtn = t.url
    ? `<a class="row-open" href="${esc(t.url)}" target="_blank" rel="noopener noreferrer" title="Open in Todoist" aria-label="Open task">${EXT_SVG}</a>`
    : "";
  return `<div class="task is-${state || "future"}" data-pri="${dispPri}">
    <span class="pri" aria-hidden="true"></span>
    <span class="title">${mdLinks(t.title)}</span>
    <span class="task-tail">${dueTag}${openBtn}</span>
  </div>`;
}

/* Render a project's tasks. When the project uses sections (Todoist
   subcategories), tasks are grouped under section headers — in the order the
   backend already sorted (today first, then overdue, then future). */
function renderProjectItems(items) {
  const keys = [];
  const byKey = {};
  let hasSections = false;
  for (const t of items) {
    const name = t.section || null;
    const key = name || "";
    if (!(key in byKey)) {
      byKey[key] = { name, html: "" };
      keys.push(key);
      if (name) hasSections = true;
    }
    byKey[key].html += renderTask(t);
  }
  if (!hasSections) return keys.map((k) => byKey[k].html).join("");
  return keys.map((k) => {
    const grp = byKey[k];
    return grp.name
      ? `<div class="task-section">
          <div class="task-section-head">${esc(grp.name)}</div>
          <div class="task-section-items">${grp.html}</div>
        </div>`
      : grp.html;
  }).join("");
}

const COLLAPSED_KEY = "bay.collapsedProjects";

function loadCollapsed() {
  try {
    return new Set(JSON.parse(localStorage.getItem(COLLAPSED_KEY) || "[]"));
  } catch {
    return new Set();
  }
}

function saveCollapsed(set) {
  try {
    localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...set]));
  } catch {
    /* ignore */
  }
}

function renderTodoist(data) {
  const body = $("todoist-body");
  if (!data) { body.innerHTML = skeleton(5); return; }
  if (!data.ok) { body.innerHTML = unavailable(data.error); return; }

  const tasks = data.tasks || [];
  const byState = (s) => tasks.filter((t) => t.due_state === s).length;
  const nToday = byState("today"), nOver = byState("overdue");
  const nLater = byState("future"), nUnsch = byState("unscheduled");
  let cnt = "clear";
  if (tasks.length) {
    cnt = `${nToday} today`;
    if (nOver) cnt += ` · ${nOver} overdue`;
    if (nLater) cnt += ` · ${nLater} later`;
    if (nUnsch) cnt += ` · ${nUnsch} unscheduled`;
  }
  $("todo-count").textContent = cnt;
  if (!tasks.length) { body.innerHTML = empty("No tasks due today"); return; }

  const groups = {};
  const order = [];
  for (const t of tasks) {
    const p = t.project || "Inbox";
    if (!groups[p]) { groups[p] = []; order.push(p); }
    groups[p].push(t);
  }

  order.sort((a, b) => {
    if (a === "Inbox" && b !== "Inbox") return -1;
    if (b === "Inbox" && a !== "Inbox") return 1;
    return a.localeCompare(b);
  });

  const collapsed = loadCollapsed();

  body.innerHTML = order.map((proj) => {
    const items = groups[proj];
    const isCollapsed = collapsed.has(proj);
    return `<div class="group${isCollapsed ? " collapsed" : ""}" data-project="${esc(proj)}">
      <button class="group-head" type="button" aria-expanded="${!isCollapsed}">
        <span class="chevron" aria-hidden="true"></span>
        <span class="group-name">${esc(proj)}</span>
        <span class="count">${items.length}</span>
      </button>
      <div class="group-items">${renderProjectItems(items)}</div>
    </div>`;
  }).join("");
}

function initCollapseToggle() {
  const body = $("todoist-body");
  body.addEventListener("click", (e) => {
    const head = e.target.closest(".group-head");
    if (!head) return;
    const group = head.closest(".group");
    if (!group) return;
    const proj = group.dataset.project || "";
    const willCollapse = !group.classList.contains("collapsed");
    group.classList.toggle("collapsed", willCollapse);
    head.setAttribute("aria-expanded", String(!willCollapse));
    const collapsed = loadCollapsed();
    if (willCollapse) collapsed.add(proj);
    else collapsed.delete(proj);
    saveCollapsed(collapsed);
  });
}

/* ---------------- z.ai quota ---------------- */
function quotaRow(m) {
  const name = m.label || "—";
  const resetMs = m.reset_at && !isNaN(Date.parse(m.reset_at)) ? Date.parse(m.reset_at) : 0;
  let pct = m.pct;
  if (pct == null && m.used != null && m.limit) pct = (m.used / m.limit) * 100;
  pct = Math.max(0, Math.min(100, Number.isFinite(pct) ? pct : 0));
  const cls = pct >= 90 ? "bad" : pct >= 70 ? "warn" : "";
  const used = (m.used != null && m.limit != null)
    ? ` <span class="lim">${shortNum(m.used)} / ${shortNum(m.limit)}</span>` : "";
  const remaining = m.remaining != null
    ? ` <span class="rem">${shortNum(m.remaining)} left</span>` : "";
  const reset = resetMs
    ? `<span class="reset-note">resets in <span class="reset-cd" data-reset="${resetMs}">—</span></span>`
    : "";
  const details = (Array.isArray(m.details) && m.details.length)
    ? `<div class="model-list">${m.details.map((d) =>
        `<div class="model-row"><span class="model-name">${esc(d.model || "—")}</span><span class="model-used">${shortNum(d.used)}</span></div>`
      ).join("")}</div>`
    : "";
  return `<div class="quota-row">
    <div class="quota-label">
      <span class="quota-name">${esc(name)}${reset}</span>
      <span class="quota-val"><span class="pct">${Math.round(pct)}%</span>${used}${remaining}</span>
    </div>
    <div class="bar ${cls}"><i style="width:${Math.max(2, pct)}%"></i></div>
    ${details}
  </div>`;
}

function updateResetCds() {
  const now = Date.now();
  for (const el of document.querySelectorAll(".reset-cd")) {
    const at = Number(el.dataset.reset);
    if (!at) { el.textContent = "—"; continue; }
    const diff = (at - now) / 1000;
    el.textContent = diff > 0 ? fmtReset(diff) : "expired";
  }
}

/* peak hours: 14:00–18:00 in UTC+8 (fixed offset, no DST) */
function renderPeak() {
  const el = $("zai-peak");
  if (!el) return;
  const now = new Date();
  const utcH = now.getUTCHours() + now.getUTCMinutes() / 60 + now.getUTCSeconds() / 3600;
  const u8 = (utcH + 8) % 24;
  const inPeak = u8 >= 14 && u8 < 18;
  let cdSec, verb;
  if (inPeak) {
    cdSec = (18 - u8) * 3600;
    verb = "ends in";
  } else {
    const toStart = u8 < 14 ? 14 - u8 : 24 - u8 + 14;
    cdSec = toStart * 3600;
    verb = "starts in";
  }
  el.className = "peak-status " + (inPeak ? "is-peak" : "off-peak");
  el.innerHTML =
    `<span class="peak-dot"></span>` +
    `<span class="peak-label">${inPeak ? "Peak hours" : "Off-peak"}</span>` +
    `<span class="peak-cd"><span class="peak-verb">${verb}</span><b>${fmtDur(cdSec)}</b><span class="peak-tz">UTC+8</span></span>`;
}

function renderZai(data) {
  const body = $("zai-body");
  if (!data) { body.innerHTML = skeleton(3); return; }
  if (!data.ok) { body.innerHTML = unavailable(data.error); return; }

  $("zai-plan").textContent = data.plan ? data.plan.toUpperCase() : "—";

  const limits = data.limits || [];
  if (!limits.length) { body.innerHTML = empty("No quota data returned"); return; }

  body.innerHTML = `<div class="quota">${limits.map(quotaRow).join("")}</div>`;
  updateResetCds();
}

/* ---------------- theme ---------------- */
const THEME_KEY = "bay.theme";
const THEME_ORDER = ["light", "dark", "auto"];
const THEME_ICONS = {
  light: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>`,
  dark: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>`,
  auto: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3v18" /><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor" stroke="none"/></svg>`,
};

function currentPref() {
  return localStorage.getItem(THEME_KEY) || "auto";
}

function autoKyivTheme() {
  const h = Number(new Intl.DateTimeFormat("en-US", {
    timeZone: "Europe/Kyiv", hour: "numeric", hour12: false,
  }).format(new Date()));
  return (h >= 7 && h < 20) ? "light" : "dark";
}

function resolvedTheme() {
  const pref = currentPref();
  return pref === "auto" ? autoKyivTheme() : pref;
}

function goIconSrc() {
  return resolvedTheme() === "dark"
    ? "static/opencode-go-icon-dark.png"
    : "static/opencode-go-icon-light.png";
}

function updateGoIcon() {
  const img = document.querySelector(".widget--go .wi");
  if (img) img.src = goIconSrc();
}

function updateThemeIcon() {
  const btn = $("theme-toggle");
  if (!btn) return;
  const pref = currentPref();
  btn.dataset.state = pref;
  btn.innerHTML = THEME_ICONS[pref] || THEME_ICONS.auto;
  btn.title = `Theme: ${pref} (resolved: ${resolvedTheme()})`;
  updateGoIcon();
}

function applyTheme() {
  const resolved = resolvedTheme();
  document.documentElement.dataset.theme = resolved;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) meta.content = resolved;
  updateThemeIcon();
}

function cycleTheme() {
  const cur = currentPref();
  const next = THEME_ORDER[(THEME_ORDER.indexOf(cur) + 1) % THEME_ORDER.length];
  localStorage.setItem(THEME_KEY, next);
  applyTheme();
}

/* ---------------- density ---------------- */
const DENSITY_KEY = "bay.density";
const DENSITY_ICONS = {
  cozy: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>`,
  compact: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M4 8h16M4 11h16M4 14h16M4 17h16"/></svg>`,
};

function currentDensity() {
  return localStorage.getItem(DENSITY_KEY) === "compact" ? "compact" : "cozy";
}

function applyDensity() {
  const d = currentDensity();
  document.documentElement.dataset.density = d;
  const btn = $("density-toggle");
  if (btn) {
    btn.innerHTML = DENSITY_ICONS[d];
    btn.title = `Density: ${d}`;
    btn.dataset.active = String(d === "compact");
  }
}

function cycleDensity() {
  localStorage.setItem(DENSITY_KEY, currentDensity() === "cozy" ? "compact" : "cozy");
  applyDensity();
}

/* ---------------- calendar fullscreen (larger view) ---------------- */
const MAX_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M16 21h3a2 2 0 0 0 2-2v-3M8 21H5a2 2 0 0 1-2-2v-3"/></svg>`;
const MIN_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3"/></svg>`;

function setCalFull(on) {
  document.body.classList.toggle("cal-fullscreen", on);
  const bd = $("cal-backdrop");
  if (bd) bd.hidden = !on;
  const btn = $("cal-expand");
  if (btn) {
    btn.dataset.on = String(on);
    btn.innerHTML = on ? MIN_SVG : MAX_SVG;
    const label = on ? "Свернуть календарь" : "Развернуть календарь";
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}

function isCalFull() {
  return document.body.classList.contains("cal-fullscreen");
}

/* ---------------- opencode go ---------------- */
function renderGo(data) {
  const body = $("go-body");
  if (!data) { body.innerHTML = skeleton(3); return; }
  if (!data.ok) { body.innerHTML = unavailable(data.error); return; }

  const limits = data.limits || [];
  if (!limits.length) { body.innerHTML = empty("No usage data"); return; }

  body.innerHTML = `<div class="quota">${limits.map((m) => quotaRow({ ...m, remaining: null })).join("")}</div>`;
  updateResetCds();
}

/* ---------------- orchestration ---------------- */
let lastData = null;
let lastMinute = -1;
let refreshIntervalMs = 60000;

function renderAll(data) {
  lastData = data;
  renderCalendar(data?.calendar);
  renderTodoist(data?.todoist);
  renderZai(data?.zai_quota);
  renderGo(data?.opencode_go);
}

function setDot(state) {
  const el = $("refresh-dot");
  el.className = "refresh-dot" + (state ? " " + state : "");
}

async function load() {
  setDot("busy");
  try {
    const r = await fetch("/api/data", {
      cache: "no-store",
      headers: PANEL_TOKEN ? { "X-Panel-Token": PANEL_TOKEN } : {},
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json();
    renderAll(j.data);
    $("updated").textContent = "updated " + relTime(j.updated_at);
    setDot(j.refreshing ? "busy" : "live");
    if (j.refresh_interval) refreshIntervalMs = j.refresh_interval * 1000;
  } catch (e) {
    $("updated").textContent = "offline";
    setDot("error");
  }
}

function tick() {
  const now = new Date();
  $("clock").textContent = `${PAD(now.getHours())}:${PAD(now.getMinutes())}:${PAD(now.getSeconds())}`;

  updateResetCds();
  renderPeak();

  const min = now.getMinutes();
  if (min !== lastMinute) {
    lastMinute = min;
    updateCalDate();
    if (currentPref() === "auto") applyTheme();
    if (lastData?.calendar?.ok) renderCalendar(lastData.calendar);
  }
}

async function init() {
  applyTheme();
  applyDensity();
  renderPeak();

  const avInit = $("avatar-init");
  if (avInit) avInit.textContent = OWNER.initials;
  const brandSub = $("brand-sub");
  if (brandSub) brandSub.textContent = OWNER.first ? `· ${OWNER.first}` : "·";

  updateCalDate();
  initCollapseToggle();
  $("theme-toggle").addEventListener("click", cycleTheme);
  $("density-toggle").addEventListener("click", cycleDensity);

  setCalFull(false);
  $("cal-expand").addEventListener("click", () => setCalFull(!isCalFull()));
  const calOpen = $("cal-open");
  if (calOpen) calOpen.innerHTML = EXT_SVG;
  const todoistBtn = document.querySelector(".widget--todo .head-btn");
  if (todoistBtn) todoistBtn.innerHTML = EXT_SVG;
  const zaiBtn = $("zai-open");
  if (zaiBtn) zaiBtn.innerHTML = EXT_SVG;
  const zaiRefresh = $("zai-refresh");
  if (zaiRefresh) {
    zaiRefresh.innerHTML = REFRESH_SVG;
    zaiRefresh.addEventListener("click", load);
  }
  const goBtn = $("go-open");
  if (goBtn) goBtn.innerHTML = EXT_SVG;
  updateGoIcon();
  $("cal-backdrop").addEventListener("click", () => setCalFull(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && isCalFull()) setCalFull(false);
  });

  renderAll(null);
  await load();
  tick();
  setInterval(tick, 1000);
  setInterval(load, refreshIntervalMs);
}

init();
