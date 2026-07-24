from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _int_env(key: str, default: int, minimum: int | None = None) -> int:
    raw = os.environ.get(key, str(default))
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        value = default
    if minimum is not None and value < minimum:
        value = minimum
    return value


def _bool_env(key: str, default: bool) -> bool:
    return str(os.environ.get(key, str(default))).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )

TODOIST_TOKEN = os.environ.get("TODOIST_TOKEN", "").strip()
TODOIST_PROJECT = os.environ.get("TODOIST_PROJECT", "").strip()

GOOGLE_CAL_IDS = [
    c.strip()
    for c in os.environ.get("GOOGLE_CAL_IDS", "").split(",")
    if c.strip()
]
# Optional per-calendar colors, in the SAME order as GOOGLE_CAL_IDS.
# e.g. GOOGLE_CAL_IDS=a,b,c  +  GOOGLE_CAL_COLORS=#4f8cff,#ec6464,#3dd68c
# Missing/empty entries fall back to the palette (or calendarList color).
GOOGLE_CAL_COLORS = [
    c.strip()
    for c in os.environ.get("GOOGLE_CAL_COLORS", "").split(",")
    if c.strip()
]
# Optional name->hex color overrides, matched as a case-insensitive substring
# of the calendar's real summary. e.g. GOOGLE_CAL_NAME_COLORS="Routine=#9b8cff,Stage=#7c6fd9"
def _parse_name_colors(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if "=" not in part:
            continue
        name, hexc = part.split("=", 1)
        name = name.strip().lower()
        hexc = hexc.strip()
        if name and hexc:
            out[name] = hexc
    return out


GOOGLE_CAL_NAME_COLORS = _parse_name_colors(os.environ.get("GOOGLE_CAL_NAME_COLORS", ""))
GOOGLE_SA_KEY = os.environ.get(
    "GOOGLE_SA_KEY", str(ROOT / "credentials" / "service-account.json")
).strip()

ZAI_API_KEY = os.environ.get("ZAI_API_KEY", "").strip()
ZAI_PLAN = os.environ.get("ZAI_PLAN", "").strip()
ZAI_SHOW_WEEKLY = _bool_env("ZAI_SHOW_WEEKLY", True)

OC_GO_WORKSPACE_ID = os.environ.get("OC_GO_WORKSPACE_ID", "").strip()
OC_GO_AUTH_COOKIE = os.environ.get("OC_GO_AUTH_COOKIE", "").strip()

REFRESH_INTERVAL = _int_env("REFRESH_INTERVAL", 60, minimum=15)
PORT = _int_env("PORT", 8492)
HOST = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
AUTH_TOKEN = os.environ.get("AUTH_TOKEN", "").strip()

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

TODOIST_API = "https://api.todoist.com/api/v1"
ZAI_QUOTA_URL = "https://api.z.ai/api/monitor/usage/quota/limit"
OC_GO_DASHBOARD = "https://opencode.ai/workspace/{}/go"
