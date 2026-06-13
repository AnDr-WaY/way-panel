# Bay Panel — Dashboard Plan

> Dashboard for the third monitor: Calendar, Todoist, Z.AI quota.

## Architecture

```
Python backend (FastAPI)  →  polls APIs every 60s  →  serves JSON + static HTML
Browser (3rd monitor)     ←  fetches /api/data      ←  renders widgets
```

Single process. One port (e.g. 8492). Zero external deps beyond Python + pip.

---

## Data Sources

| Source | Auth | Endpoint |
|--------|------|----------|
| Todoist | Bearer token (personal) | `GET https://api.todoist.com/api/v1/tasks?filter=today` |
| Google Calendar | Service Account JSON key | `google.oauth2.service_account` → Calendar API v3 `events.list` |
| Z.AI Coding Plan | API key (no "Bearer" prefix) | `GET https://api.z.ai/api/monitor/usage/quota/limit` |

---

## Project Structure

```
bay-panel/
├── PLAN.md              ← this file
├── requirements.txt
├── server.py            ← FastAPI app (backend + static files)
├── config.py            ← env vars, paths, constants
├── sources/
│   ├── todoist.py       ← fetch today's tasks, filter by project
│   ├── calendar.py      ← fetch today's events via Service Account
│   └── zai_quota.py     ← fetch quota limits from Z.AI Monitor API
├── static/
│   ├── index.html       ← single-page dashboard
│   ├── style.css        ← dark theme, grid layout for 3 widgets
│   └── app.js           ← fetch /api/data, render, auto-refresh 60s
└── credentials/
    └── .gitkeep         ← service-account.json goes here (gitignored)
```

---

## Step-by-Step for Agent

### Step 1 — Scaffold
- Create the project structure above.
- `requirements.txt`: `fastapi`, `uvicorn`, `google-auth`, `google-api-python-client`, `httpx`.
- `credentials/` in `.gitignore`.

### Step 2 — config.py
Read from environment variables:
```
TODOIST_TOKEN     — from Todoist Settings → Integrations → API Token
GOOGLE_CAL_ID     — your calendar email (e.g. andrii@gmail.com)
GOOGLE_SA_KEY     — path to service-account JSON key
ZAI_API_KEY       — from https://z.ai/manage-apikey/apikey-list
ZAI_PLAN          — "lite" | "pro" | "max" (for quota display)
TODOIST_PROJECT   — optional project name to filter tasks
REFRESH_INTERVAL  — seconds between API polls (default 60)
PORT              — default 8492
```

### Step 3 — sources/todoist.py
```
GET /api/v1/tasks?filter=today
GET /api/v1/projects  (for project name → ID mapping)

If TODOIST_PROJECT is set: filter=today & #{project_name}
Return: [{ title, project, due, priority, labels }]
```

### Step 4 — sources/calendar.py
```
1. Load service account credentials from JSON key file
2. credentials.with_subject(GOOGLE_CAL_ID) — impersonate your email
3. Build calendar v3 service
4. events.list(calendarId=GOOGLE_CAL_ID, timeMin=today_start, timeMax=today_end, singleEvents=True, orderBy=startTime)
Return: [{ summary, start, end, location }]
```

### Step 5 — sources/zai_quota.py
```
GET https://api.z.ai/api/monitor/usage/quota/limit
Headers: Authorization: {ZAI_API_KEY}  (NO "Bearer" prefix!)
         Accept-Language: en-US,en
         Content-Type: application/json

Return: { five_hour_pct, weekly_pct, mcp_pct, tokens_used, tokens_limit, resets_in }
```

### Step 6 — server.py
```python
# FastAPI app
# Mount static/ at /
# GET /api/data → { calendar, todoist, zai_quota, updated_at }
# Background task: refresh all sources every REFRESH_INTERVAL
# Cache results in-memory (don't hit APIs on every browser request)
```

### Step 7 — static/index.html + style.css + app.js
- Dark theme (dark bg, colored accents per widget).
- CSS Grid: 3 columns — Calendar | Todoist | Z.AI Quota.
- Auto-refresh: `setInterval(fetch, 60000)`.
- Calendar widget: list of today's events with time.
- Todoist widget: tasks grouped by project, priority indicators.
- Z.AI widget: progress bars (5h, weekly, MCP), token count, reset countdown.

---

## Manual Steps (for Andrii, before running)

### 1. Todoist token
Go to **Todoist → Settings → Integrations → API Token**. Copy it.

### 2. Google Calendar Service Account
1. Go to [Google Cloud Console](https://console.cloud.google.com) → Create project
2. Enable **Google Calendar API**
3. **IAM → Service Accounts → Create** → download JSON key → put in `credentials/`
4. Copy the service account email (e.g. `bay-panel@project.iam.gserviceaccount.com`)
5. Open **Google Calendar** → your calendar settings → **Share with specific people** → paste that email → give "See all event details"
6. Set `GOOGLE_CAL_ID` = your Gmail address, `GOOGLE_SA_KEY` = path to the JSON file

### 3. Z.AI API key
Go to [z.ai/manage-apikey/apikey-list](https://z.ai/manage-apikey/apikey-list). Copy existing key or create one.

### 4. Run
```bash
cd ~/Code/bay-panel
pip install -r requirements.txt
export TODOIST_TOKEN=...
export GOOGLE_CAL_ID=...
export GOOGLE_SA_KEY=./credentials/service-account.json
export ZAI_API_KEY=...
export ZAI_PLAN=pro
python server.py
# Open http://localhost:8492 in browser → pin to third monitor
```
