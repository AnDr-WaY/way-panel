from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta
from pathlib import Path

import config
from sources import safe_error

log = logging.getLogger("bay-panel.calendar")

_PALETTE = [
    "#4f8cff",
    "#ec6464",
    "#3dd68c",
    "#f5b54a",
    "#b07cff",
    "#4fd1c5",
]


def _day_bounds() -> tuple[str, str]:
    now = datetime.now().astimezone()
    start = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
    end = start + timedelta(days=7)
    return start.isoformat(), end.isoformat()


def _event_date(start_str) -> str | None:
    if not start_str:
        return None
    try:
        dt = datetime.fromisoformat(str(start_str).replace("Z", "+00:00"))
    except ValueError:
        return None
    d = dt.astimezone().date() if dt.tzinfo else dt.date()
    return d.isoformat()


def _event_color_map(service) -> dict[str, str]:
    """Google's standard event-color palette (colorId -> background hex).

    This is the *real* palette Google Calendar uses, fetched live via the
    Colors endpoint. Accessible to a service account. Per-event `colorId`
    values (set in Google Calendar UI) map to these hexes, so events render
    in the exact color the user sees. Returns {} on any failure — callers
    then fall back to the calendar-level / rotating palette color.
    """
    try:
        resp = service.colors().get().execute()
    except Exception as exc:
        safe_error("calendar:colors", exc)
        return {}
    out: dict[str, str] = {}
    for cid, val in (resp.get("event") or {}).items():
        bg = val.get("background") if isinstance(val, dict) else None
        if bg:
            out[str(cid)] = bg
    return out


# Calendar-summary keyword -> hex. Matched case-insensitively as a substring
# of the calendar's real summary (fetched via calendars().get). The names below
# are the user's actual Google Calendar summaries. GOOGLE_CAL_NAME_COLORS env
# adds/overrides.
_BUILTIN_NAME_COLORS: dict[str, str] = {
    # Routine — purple
    "routine": "#9b8cff",
    "рутин": "#9b8cff",
    # Study (the "stage" one) — slightly darker lavender
    "study": "#7c6fd9",
    "учеб": "#7c6fd9",
    "стад": "#7c6fd9",
    # Todoist (synced calendar) — red, like the tasks widget
    "todoist": "#ec6464",
    # Optional — brown
    "optional": "#a9744b",
    # Main (primary) — yellow
    "main": "#f5c343",
    "основн": "#f5c343",
}

# Hex used for the primary user calendar when no keyword matches it.
_PRIMARY_COLOR = "#f5c343"


def _calendar_summary(service, cal_id: str) -> str | None:
    """Best-effort real name of a calendar via calendars().get.

    calendarList is empty for a pure service account (sharing grants events
    but not a list entry), but calendars().get still returns the summary for
    any calendar we can read. Used both for nicer UI labels and name->color
    matching.
    """
    try:
        meta = service.calendars().get(calendarId=cal_id).execute()
        return meta.get("summary")
    except Exception as exc:
        safe_error(f"calendar:{cal_id}:meta", exc)
        return None


def _is_primary_calendar(cal_id: str) -> bool:
    cid = (cal_id or "").lower()
    return "calendar.google.com" not in cid


def _color_for_name(name: str | None) -> str | None:
    merged = {**_BUILTIN_NAME_COLORS, **config.GOOGLE_CAL_NAME_COLORS}
    n = (name or "").lower()
    for kw, hexc in merged.items():
        if kw and kw in n:
            return hexc
    return None


def _list_events_sync() -> list[dict]:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        config.GOOGLE_SA_KEY, scopes=config.CALENDAR_SCOPES
    )
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)

    time_min, time_max = _day_bounds()

    # Fetch the service account's calendarList ONCE (best-effort). The list only
    # contains calendars the SA has explicitly subscribed to — *sharing* a
    # calendar grants events access but does NOT add it to the list, so for a
    # pure service account this is usually empty. Entries matching a configured
    # ID yield a real background color; the rest fall back to the rotating
    # palette. One call instead of one-per-calendar avoids per-calendar 404 spam.
    cal_meta: dict[str, dict] = {}
    try:
        page_token = None
        while True:
            page = (
                service.calendarList()
                .list(maxResults=250, pageToken=page_token)
                .execute()
            )
            for entry in page.get("items", []):
                cal_meta[entry.get("id")] = {
                    "name": entry.get("summaryOverride")
                    or entry.get("summary")
                    or entry.get("id"),
                    "color": entry.get("backgroundColor"),
                }
            page_token = page.get("nextPageToken")
            if not page_token:
                break
        matched = sum(1 for c in config.GOOGLE_CAL_IDS if c in cal_meta)
        log.info(
            "calendarList: %d entries, %d/%d configured calendars matched",
            len(cal_meta),
            matched,
            len(config.GOOGLE_CAL_IDS),
        )
    except Exception as exc:
        safe_error("calendar:list", exc)

    event_colors = _event_color_map(service)
    log.info("event color palette: %d entries", len(event_colors))

    all_events: list[dict] = []

    for idx, cal_id in enumerate(config.GOOGLE_CAL_IDS):
        meta = cal_meta.get(cal_id) or {}
        # Real calendar name (best-effort) — falls back to calendarList name or id.
        cal_summary = _calendar_summary(service, cal_id)
        cal_name = cal_summary or meta.get("name") or cal_id
        # Color priority:
        #   explicit ordered env > name-keyword match > primary-calendar yellow
        #   > calendarList color > rotating palette.
        env_color = (
            config.GOOGLE_CAL_COLORS[idx]
            if idx < len(config.GOOGLE_CAL_COLORS)
            else None
        )
        name_color = _color_for_name(cal_name)
        primary_color = (
            _PRIMARY_COLOR if (_is_primary_calendar(cal_id) and not name_color) else None
        )
        color = (
            env_color
            or name_color
            or primary_color
            or meta.get("color")
            or _PALETTE[idx % len(_PALETTE)]
        )
        log.info(
            "calendar %s [%s]: color=%s", cal_id, cal_name, color
        )

        try:
            result = (
                service.events()
                .list(
                    calendarId=cal_id,
                    timeMin=time_min,
                    timeMax=time_max,
                    singleEvents=True,
                    orderBy="startTime",
                    maxResults=50,
                )
                .execute()
            )

            for ev in result.get("items", []):
                if ev.get("status") == "cancelled":
                    continue
                start = ev.get("start", {})
                end = ev.get("end", {})
                start_str = start.get("dateTime") or start.get("date")
                # Google hides the summary for calendars shared as "free/busy
                # only"; flag those so the UI can dim them.
                summary = ev.get("summary")
                # Per-event color wins over the calendar color: resolve the
                # event's own colorId against the live Google palette so it
                # matches what the user sees in Google Calendar.
                ev_cid = ev.get("colorId")
                ev_color = (
                    event_colors.get(str(ev_cid)) if ev_cid else None
                ) or color
                all_events.append(
                    {
                        "summary": summary or "Busy",
                        "_busy": not summary,
                        "start": start_str,
                        "end": end.get("dateTime") or end.get("date"),
                        "all_day": bool(start.get("date")),
                        "location": ev.get("location"),
                        "html_link": ev.get("htmlLink"),
                        "calendar": cal_name,
                        "color": ev_color,
                        "date": _event_date(start_str),
                    }
                )
        except Exception as exc:
            safe_error(f"calendar:{cal_id}:events", exc)
            all_events.append(
                {
                    "summary": "Calendar unavailable",
                    "calendar": cal_name,
                    "start": None,
                    "end": None,
                    "all_day": False,
                    "_error": True,
                }
            )

    # Sort by start time
    all_events.sort(key=lambda x: x.get("start") or "")
    return all_events


async def fetch() -> dict:
    if not config.GOOGLE_CAL_IDS:
        return {"ok": False, "error": "GOOGLE_CAL_IDS not configured", "events": []}
    if not Path(config.GOOGLE_SA_KEY).exists():
        return {
            "ok": False,
            "error": "Google service account key not found",
            "events": [],
        }

    try:
        events = await asyncio.to_thread(_list_events_sync)
        if events and all(e.get("_error") for e in events):
            return {
                "ok": False,
                "error": "No calendars accessible to the service account",
                "events": [],
            }
        return {"ok": True, "events": events}
    except Exception as exc:
        return {"ok": False, "error": safe_error("Calendar", exc), "events": []}
