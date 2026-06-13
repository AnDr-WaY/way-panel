from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

import config
from sources import safe_error

# Tasks are bucketed/sorted relative to "today" in the user's local timezone,
# matching the calendar widget (Europe/Kyiv).
_TZ = ZoneInfo("Europe/Kyiv")


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {config.TODOIST_TOKEN}"}


def _extract_items(payload) -> list[dict]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = (
            payload.get("results")
            or payload.get("tasks")
            or payload.get("items")
            or payload.get("data")
            or []
        )
    else:
        items = []
    return [it for it in items if isinstance(it, dict)]


async def _get_all(client, url, params=None) -> list[dict]:
    """Follow cursor pagination for any list endpoint (tasks/projects/sections)."""
    base = dict(params or {})
    out: list[dict] = []
    cursor = None
    for _ in range(50):  # hard safety cap (~10k items)
        q = dict(base)
        if cursor:
            q["cursor"] = cursor
        resp = await client.get(url, headers=_headers(), params=q)
        resp.raise_for_status()
        data = resp.json()
        out.extend(_extract_items(data))
        cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not cursor:
            break
    return out


def _due_day(due) -> str | None:
    if not due:
        return None
    date = due.get("date") if isinstance(due, dict) else None
    if not date:
        return None
    return str(date)[:10]


def _today_key() -> str:
    return datetime.now(_TZ).date().isoformat()


def _rank(day, today: str) -> int:
    """Sort rank: today first, then overdue, then future, then undated last."""
    if not day:
        return 3
    if day == today:
        return 0
    if day < today:
        return 1
    return 2


def _state(day, today: str) -> str:
    if not day:
        return "unscheduled"
    if day == today:
        return "today"
    if day < today:
        return "overdue"
    return "future"


async def fetch() -> dict:
    if not config.TODOIST_TOKEN:
        return {"ok": False, "error": "TODOIST_TOKEN not configured", "tasks": []}

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            # The v1 /tasks endpoint ignores a `filter` param, so we pull all
            # active tasks and select/sort in-app (overdue + today + future).
            raw_tasks = await _get_all(
                client, f"{config.TODOIST_API}/tasks", {"limit": 200}
            )

            projects: dict[str, str] = {}
            try:
                for proj in await _get_all(client, f"{config.TODOIST_API}/projects"):
                    projects[str(proj.get("id"))] = proj.get("name", "—")
            except Exception:
                pass

            sections: dict[str, dict] = {}
            try:
                for sec in await _get_all(client, f"{config.TODOIST_API}/sections"):
                    sections[str(sec.get("id"))] = {
                        "name": sec.get("name", ""),
                        "order": sec.get("section_order", 0) or 0,
                    }
            except Exception:
                pass

        today = _today_key()

        tasks = []
        for t in raw_tasks:
            day = _due_day(t.get("due"))
            project = projects.get(str(t.get("project_id")), "Inbox")
            if config.TODOIST_PROJECT and project != config.TODOIST_PROJECT:
                continue
            sec = sections.get(str(t.get("section_id") or ""))
            tasks.append(
                {
                    "id": t.get("id"),
                    "title": t.get("content", ""),
                    "project": project,
                    "section": sec["name"] if sec else None,
                    "_sec_order": sec["order"] if sec else -1,
                    "priority": t.get("priority", 1),
                    "due": day,
                    "due_state": _state(day, today),
                    "labels": t.get("labels", []),
                    "url": t.get("url"),
                }
            )

        # Final render order: project -> section -> date-bucket -> priority -> title.
        # Undated tasks sort last (their due is null, coerced to a high sentinel).
        tasks.sort(
            key=lambda x: (
                x["project"],
                x["_sec_order"],
                _rank(x["due"], today),
                x["due"] or "9999-99-99",
                x["priority"] * -1,
                x["title"].lower(),
            )
        )
        for x in tasks:
            x.pop("_sec_order", None)

        return {"ok": True, "tasks": tasks}
    except httpx.HTTPStatusError as exc:
        return {
            "ok": False,
            "error": f"Todoist API {exc.response.status_code}",
            "tasks": [],
        }
    except Exception as exc:
        return {"ok": False, "error": safe_error("Todoist", exc), "tasks": []}
