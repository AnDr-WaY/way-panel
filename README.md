# WaY Panel

> A personal, always-on dashboard built for a second (or third) monitor.
> Calendar · Todoist tasks · Z.AI usage — at a glance, refreshed automatically.

WaY Panel is a lightweight single-process dashboard that aggregates the three
things I check most often during the day — my **Google Calendar**, my **Todoist**
tasks, and my **Z.AI coding-plan quota** — into one clean, dark, glanceable page.
I run it on a spare monitor so I never have to tab-switch to see what's next.

> 🧑‍💻 **Personal project.** This is built for my own daily use. It is open and
> **forkable** — feel free to adapt it to your own setup. See
> [License](#license).

---

## Features

- **📅 Calendar** — 7-day week grid *and* agenda view, one toggle away. Events are
  colored per calendar (or per-event, pulled live from Google's palette). A "now"
  badge highlights the current event; tap to expand into a fullscreen layout.
- **✅ Todoist tasks** — grouped by project (Inbox first), collapsible, with
  sections preserved. Tasks are bucketed by due state — *today / overdue / future /
  unscheduled* — and sorted by priority. Markdown links render as real anchors.
- **📊 Z.AI usage** — live quota bars for the 5-hour window, tool-use (TIME) limit,
  and weekly cap, each with a live countdown to reset. A peak-hours indicator
  (14:00–18:00 UTC+8) shows when traffic is heavy.
- **🌗 Theme** — light / dark / **auto** (auto follows Kyiv local time), with a
  persisted 3-state toggle.
- **🗂 Density** — cozy / compact toggle, also persisted.
- **🔒 Local & private** — binds to `127.0.0.1` by default, secrets stay in `.env`,
  and an optional `AUTH_TOKEN` gates the API.
- **⚡ Single process** — one Python process, one port, zero database. Results are
  cached in memory and polled in the background so the browser never blocks.

---

## How it works

```
Python backend (FastAPI)  →  polls all 3 APIs every 60s  →  caches in memory
Browser (2nd monitor)     ←  GET /api/data               ←  renders widgets
```

- `server.py` — FastAPI app: serves the static dashboard + a cached JSON API.
- `config.py` — reads everything from environment variables / `.env`.
- `sources/todoist.py` — pulls active tasks, sorts & buckets them by due state.
- `sources/calendar.py` — reads calendars via a Google service account, resolves
  per-event colors from Google's live palette.
- `sources/zai_quota.py` — fetches Z.AI quota limits with retry/backoff.
- `static/` — single-page dashboard (`index.html`, `style.css`, `app.js`).

---

## Tech stack

| Layer    | Tech |
|----------|------|
| Backend  | Python 3.12, FastAPI, Uvicorn |
| HTTP     | httpx |
| Google   | google-auth, google-api-python-client |
| Frontend | Vanilla HTML/CSS/JS (no build step) |
| Config   | python-dotenv (`./.env`) |

---

## Quick start

### 1. Install

```bash
git clone https://github.com/<you>/way_panel.git
cd way_panel

# Python 3.12+ recommended
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure

Copy the example env file and fill in your keys:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|----------|:--------:|-------------|
| `TODOIST_TOKEN` | ✅ | Todoist → Settings → Integrations → API Token |
| `TODOIST_PROJECT` | — | Restrict tasks to one project by name |
| `GOOGLE_CAL_IDS` | ✅ | Comma-separated Google Calendar IDs |
| `GOOGLE_SA_KEY` | ✅ | Path to a Google service-account JSON key |
| `ZAI_API_KEY` | ✅ | From [z.ai/manage-apikey](https://z.ai/manage-apikey/apikey-list) |
| `ZAI_PLAN` | — | Display label: `lite` / `pro` / `max` |
| `ZAI_SHOW_WEEKLY` | — | Show the weekly limit row (`false` by default) |
| `REFRESH_INTERVAL` | — | Seconds between polls (default `60`, min `15`) |
| `PORT` | — | Server port (default `8492`) |
| `HOST` | — | Bind address (default `127.0.0.1`) |
| `AUTH_TOKEN` | — | Optional token gating `/api/*` |

### 3. Run

```bash
python server.py
# → open http://localhost:8492 and pin it to your second monitor
```

If you set `AUTH_TOKEN`, pass it in the URL: `http://localhost:8492/?token=…`.

---

## Google Calendar setup (service account)

Service accounts can read calendars without OAuth dance:

1. In the [Google Cloud Console](https://console.cloud.google.com), create a
   project and **enable the Google Calendar API**.
2. **IAM → Service accounts → Create**, then download the **JSON key** and place
   it in `credentials/` (it's gitignored).
3. Copy the service-account email
   (`…@project.iam.gserviceaccount.com`).
4. In **Google Calendar → Settings → Share with specific people**, paste that
   email and grant **"See all event details"**.
5. Set `GOOGLE_CAL_IDS` to the calendar IDs you want to show and `GOOGLE_SA_KEY`
   to the path of the JSON key.

> Find a Calendar ID: calendar.google.com → ⋮ → *Settings* → *Integrate calendar*.

---

## Pin to a monitor (auto-start)

For a permanent second-screen dashboard, run it on login. Example systemd user
unit:

```ini
# ~/.config/systemd/user/way-panel.service
[Unit]
Description=WaY Panel dashboard
After=network-online.target

[Service]
WorkingDirectory=%h/Code/way_panel
ExecStart=%h/Code/way_panel/.venv/bin/python server.py
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now way-panel.service
```

Then point the spare monitor's browser at `http://localhost:8492`, fullscreen it,
and you're done.

---

## Security

This repo was reviewed before publishing as **public**:

- **No secrets are tracked.** `.env`, service-account keys (and any `*.pem` /
  `*.key`) are gitignored. Verified with `git ls-files` + a pattern scan of all
  tracked files — no tokens, API keys, emails, or private keys are present.
- `.env.example` ships with **empty** values only — a template, never real keys.
- The server binds to **`127.0.0.1`** by default (loopback only), so the dashboard
  isn't exposed to the network unless you change `HOST`.
- An optional **`AUTH_TOKEN`** gates the JSON API (`X-Panel-Token` header or
  `?token=` query) for anyone who wants it on a shared machine.
- Calendar/Z.AI access is **read-only** (`calendar.readonly` scope; GET-only calls).

> ⚠️ If you expose this beyond localhost, set `AUTH_TOKEN` and a strong `HOST`
> policy. Rotate any key if you ever accidentally commit one.

---

## Project structure

```
way_panel/
├── server.py            # FastAPI app: static + cached JSON API
├── config.py            # env-driven configuration
├── sources/
│   ├── todoist.py       # tasks: sort, bucket, project/section grouping
│   ├── calendar.py      # service-account calendar read + color resolution
│   └── zai_quota.py     # Z.AI quota normalize + retry/backoff
├── static/
│   ├── index.html       # single-page dashboard
│   ├── style.css        # dark/light theme, grid layout
│   └── app.js           # fetch /api/data, render, auto-refresh
├── credentials/         # service-account JSON goes here (gitignored)
├── .env.example         # copy → .env and fill in
└── requirements.txt
```

---

## License

Personal-use project. The source is open and **freely forkable** — adapt it for
your own setup. No warranty; provided as-is. If you fork it, a nod back is
appreciated but not required.

---

---

<sub>Built as a personal always-on dashboard for a second monitor.</sub>
