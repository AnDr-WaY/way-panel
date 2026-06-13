from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import httpx

import config
from sources import safe_error

# Z.AI limit type -> display label. Verified against the live response:
#   TIME_LIMIT   -> cap of 4000 with a search-prime/web-reader/zread breakdown,
#                   ~3-day reset  => the *tool use* quota.
#   TOKENS_LIMIT -> percentage only, ~4h reset => the *5-hour window*.
_LABELS = {
    "TIME_LIMIT": "Tool use",
    "TOKENS_LIMIT": "5-hour window",
    "WEEKLY_LIMIT": "Weekly",
}

# Limits shown unconditionally. Any other type (e.g. a weekly limit, present
# only on some plans) is shown only when ZAI_SHOW_WEEKLY is enabled.
_ALWAYS_SHOWN = {"TIME_LIMIT", "TOKENS_LIMIT"}

# api.z.ai intermittently resets the TCP connection (~50% of single attempts
# fail with ConnectError), and the resets tend to cluster. Retry with a short
# rising backoff so attempts spread out and ride through transient windows —
# at 5 attempts the all-fail rate drops to a few percent.
_MAX_ATTEMPTS = 5
_RETRY_BACKOFFS = (0.5, 0.8, 1.3, 2.0)


def _iso_from_ms(ms) -> str | None:
    if not isinstance(ms, (int, float)) or ms <= 0:
        return None
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _window_hours(lim: dict) -> float | None:
    """Hours remaining until this limit resets (None if unknown)."""
    ms = lim.get("nextResetTime")
    if not isinstance(ms, (int, float)) or ms <= 0:
        return None
    try:
        return (ms / 1000 - time.time()) / 3600
    except (OverflowError, OSError, ValueError):
        return None


def normalize(data) -> dict:
    if not isinstance(data, dict):
        return {"plan": config.ZAI_PLAN, "limits": []}

    payload = data.get("data")
    if not isinstance(payload, dict):
        return {"plan": config.ZAI_PLAN, "limits": []}

    plan = payload.get("level") or config.ZAI_PLAN or None
    limits: list[dict] = []

    # Display order: 5-hour window first, then Tool use, then Weekly.
    _order = {"TOKENS_LIMIT": 0, "TIME_LIMIT": 1}
    raw_limits = [
        lim for lim in (payload.get("limits", []) or []) if isinstance(lim, dict)
    ]
    # Reset window length per limit (hours until nextResetTime).
    windows = {id(lim): _window_hours(lim) for lim in raw_limits}

    # Z.AI reports the weekly cap as a second TOKENS_LIMIT (same type as the
    # 5-hour window). Distinguish by reset window: the weekly one resets in
    # days, the 5-hour one in hours. With 2+ token limits, the longest window
    # is the weekly one.
    token_limits = [lim for lim in raw_limits if lim.get("type") == "TOKENS_LIMIT"]
    weekly_ids: set[int] = set()
    if len(token_limits) >= 2:
        longest = max(token_limits, key=lambda lim: windows.get(id(lim), -1) or -1)
        weekly_ids.add(id(longest))

    def _win(id_):
        w = windows.get(id_)
        return w if w is not None else float("inf")

    raw_limits.sort(key=lambda lim: (_order.get(lim.get("type"), 99), _win(id(lim))))

    for lim in raw_limits:
        ltype = lim.get("type")
        if ltype not in _ALWAYS_SHOWN and not config.ZAI_SHOW_WEEKLY:
            continue
        if ltype == "TOKENS_LIMIT":
            if len(token_limits) >= 2:
                is_weekly = id(lim) in weekly_ids
            else:
                w = windows.get(id(lim))
                is_weekly = w is not None and w >= 24
            label = "Weekly" if is_weekly else "5-hour window"
        else:
            label = _LABELS.get(ltype, ltype or "—")
        entry = {
            "label": label,
            "pct": lim.get("percentage"),
            "used": lim.get("currentValue"),
            "limit": lim.get("usage"),
            "remaining": lim.get("remaining"),
            "reset_at": _iso_from_ms(lim.get("nextResetTime")),
        }
        details = lim.get("usageDetails")
        if isinstance(details, list):
            entry["details"] = [
                {"model": d.get("modelCode"), "used": d.get("usage")}
                for d in details
                if isinstance(d, dict)
            ]
        limits.append(entry)

    return {"plan": plan, "limits": limits}


async def fetch() -> dict:
    if not config.ZAI_API_KEY:
        return {"ok": False, "error": "ZAI_API_KEY not configured"}

    headers = {
        "Authorization": config.ZAI_API_KEY,
        "Accept-Language": "en-US,en",
        "Content-Type": "application/json",
    }

    last_exc: Exception | None = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(config.ZAI_QUOTA_URL, headers=headers)
                resp.raise_for_status()
                return {"ok": True, **normalize(resp.json())}
        except httpx.HTTPStatusError as exc:
            # Retry server errors / rate limits; bail on hard client errors.
            code = exc.response.status_code
            if code != 429 and code < 500:
                return {"ok": False, "error": f"Z.AI API {code}"}
            last_exc = exc
        except httpx.RequestError as exc:
            last_exc = exc
        if attempt + 1 < _MAX_ATTEMPTS:
            await asyncio.sleep(_RETRY_BACKOFFS[min(attempt, len(_RETRY_BACKOFFS) - 1)])

    return {"ok": False, "error": safe_error("Z.AI", last_exc)}
