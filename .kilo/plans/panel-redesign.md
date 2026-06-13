# Panel Redesign — Implementation Plan

> Redesign of `way_panel`: collapsible Todoist projects (Inbox first), a fixed &
> properly-rendered Z.AI quota (no raw JSON), a Calendar covering Today + Tomorrow
> colored per calendar, a date in the Calendar header, and a light theme with a
> 3-state toggle (manual + persisted + Kyiv-time auto).

The brand icon stays as-is per request.

---

## 0. Root-cause findings (no guessing)

**Z.AI quota "doesn't fetch" — false.** `GET /api/monitor/usage/quota/limit` returns
`200 OK` (works both with and without `Bearer`). The real bug is in
`sources/zai_quota.py::normalize()`: it greps for keys like `5used`, `weekused`,
`mcpused`, which **do not exist** in the actual response. Real shape is:

```jsonc
{ "code": 200, "data": { "level": "max", "limits": [
  { "type": "TIME_LIMIT",   "usage": 4000, "currentValue": 7, "remaining": 3993,
    "percentage": 1, "nextResetTime": 1781635983997, /* epoch ms */
    "usageDetails": [{"modelCode":"search-prime","usage":7}, ...] },
  { "type": "TOKENS_LIMIT", "percentage": 1, "nextResetTime": 1781373131522 }
]}, "success": true }
```

So every metric ends up `null` → frontend falls back to `rawList()` (raw JSON).
Fix = rewrite `normalize()` to parse `data.limits[]`. No network/auth change needed.

**Calendar window** is today-only (`timeMax = today + 1d`). Needs `today + 2d`.
**Calendar color** is never fetched; all events look identical.

---

## 1. Todoist — collapsible projects, Inbox first
**Files:** `static/app.js` (`renderTodoist`), `static/style.css`, `static/index.html`.

- Keep backend `sources/todoist.py` unchanged (already returns `project` per task).
- In `renderTodoist`, after building groups, **sort `order`** so `"Inbox"` is always
  index 0, the rest alphabetical.
- Make each `.group-head` a clickable button with a **chevron** + name + count badge.
  Clicking toggles `.collapsed` on that group (no full re-render → scroll preserved).
- Persist collapsed set to `localStorage["bay.collapsedProjects"]` (JSON array).
  On render, read it to set initial collapsed state per project.
- CSS: `.group-head { cursor: pointer }`, chevron rotates via `.group.collapsed`,
  `.group.collapsed .group-items { display: none }`.

## 2. Z.AI quota — fix normalize + render as a nice list (never JSON)
**Files:** `sources/zai_quota.py`, `static/app.js` (`renderZai`), `static/style.css`.

- Rewrite `normalize(resp)` to read `resp["data"]["limits"]` (guards for non-dict):
  - `level` from `data.level` (fallback `config.ZAI_PLAN`) → shown as plan badge.
  - For each limit:
    - `label`: `TIME_LIMIT` → **"5-hour window"**, `TOKENS_LIMIT` → **"Weekly tokens"**
      (user-confirmed), else the raw `type`.
    - `pct` ← `percentage` (already a 0–100 number, e.g. `1`).
    - `used` ← `currentValue`, `limit` ← `usage` (the API's "usage" is the cap),
      `remaining` ← `remaining` (only present on TIME_LIMIT).
    - `reset_at` ← ISO from `nextResetTime` (epoch **ms** → `/1000`, UTC iso).
    - `details` ← `usageDetails` mapped to `{model, used}` (TIME_LIMIT only).
  - Return `{"plan": level, "limits": [...]}`.
- Drop the `raw` fallback display entirely. If `limits` is empty → friendly `empty()`.
- Frontend `renderZai`: render `data.limits` as progress bars (reuse `quotaRow`),
  each with pct + `used/limit` + remaining; render `details` as a small nested
  model list under the 5-hour row.
- Reset countdown: each limit row gets `<span class="reset-cd" data-reset="<ms>">`.
  Generalize `tick()` to update **all** `.reset-cd` spans (drop the single `zaiResetsAt`).

## 3. Calendar — Today + Tomorrow, colored per calendar, date in header
**Files:** `sources/calendar.py`, `static/app.js`, `static/style.css`, `static/index.html`.

Backend `_list_events_sync`:
- Window: `timeMax = start + timedelta(days=2)` (full today + full tomorrow).
- Replace `calendars().get(...)` with **`calendarList().get(calendarId=cal_id)`** to
  fetch `backgroundColor` per calendar; store `cal_color[cal_id]`. Fallback to a
  rotating palette color if the API omits it (5 calendars configured).
- Per event add:
  - `color`  ← the calendar's `backgroundColor`.
  - `day`    ← `"today"` / `"tomorrow"` (compare event start local date to today / +1d).

Frontend `renderCalendar`:
- Split events into Today / Tomorrow sections (ordered headers), keep time order within.
- Apply color per event via inline `style="--ev-color:#hex"`: left accent border,
  colored time text, and a small color dot. Reuse the existing `.event.now` highlight
  but tint it with `--ev-color`.
- Count sub: `"3 today · 1 tomorrow"` (in `#cal-count`).
- Date in header: add `<div class="widget-date" id="cal-date">` to the Calendar head;
  fill it each tick via `Intl.DateTimeFormat` in **Europe/Kyiv** (e.g. `Sat, 13 Jun`).

## 4. Light theme + 3-state toggle (manual / persisted / Kyiv-time auto)
**Files:** `static/style.css`, `static/index.html`, `static/app.js`.

- `index.html`: topbar gets a theme button `<button id="theme-toggle">` (sun/moon/auto
  icon). Calendar head gets `#cal-date` (see §3).
- `style.css`: add `:root[data-theme="light"]` overrides for all CSS vars
  (`--bg`, `--bg-surface`, `--bg-elevated`, `--bg-hover`, `--border`,
  `--border-strong`, `--text`, `--text-muted`, `--text-dim`, and the `*-soft`
  accents). Keep `--cal/--todo/--zai/--ok/--warn/--bad` saturated but bump soft
  variants for contrast. `dark` stays the default `[data-theme="dark"]`.
- `app.js` theme logic:
  - `localStorage["bay.theme"]` ∈ `"light" | "dark" | "auto"`.
  - `autoKyivTheme()`: read Kyiv hour via
    `Intl.DateTimeFormat('en-US',{timeZone:'Europe/Kyiv',hour:'numeric',hour12:false})`;
    **07:00 ≤ hour < 20:00 → light**, else dark (threshold easy to change).
  - `applyTheme()`: if pref is `auto`/unset → compute from Kyiv; else use pref.
    Sets `document.documentElement.dataset.theme`.
  - `cycleTheme()`: light → dark → auto → light; updates icon + persists.
  - Re-evaluate auto each minute inside `tick()` so day/night flips on its own.

## 5. Verification
- `ruff check .` (project has ruff; no type-checker configured).
- Start server, `curl -s localhost:8492/api/data | python -m json.tool` and confirm:
  - `zai_quota.limits[]` populated with `pct`/`used`/`limit`/`reset_at` (no raw dump).
  - `calendar.events[]` carry `color` + `day` for both today and tomorrow.
  - `todoist.tasks[]` unchanged.
- Browser manual checks:
  - Quota shows bars + per-model list, not JSON; reset countdowns tick.
  - Calendar shows Today & Tomorrow sections, events tinted per calendar, date in head.
  - Tasks: Inbox group first; clicking a project header collapses/expands and persists
    after reload.
  - Theme button cycles light/dark/auto; auto follows Kyiv clock; choice persists.

## 6. Out of scope / notes
- `GOOGLE_IMPERSONATE` env var exists but isn't read by `config.py` — left untouched.
- Event-level `colorId` palette override is intentionally skipped (user asked for
  *calendar* color). Can add later.
- `GOOGLE_CAL_IDS` has 5 calendars → palette fallback rotates cleanly across them.
