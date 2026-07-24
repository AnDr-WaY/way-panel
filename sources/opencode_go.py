from __future__ import annotations

import re
import time
from datetime import datetime, timezone

import httpx

import config
from sources import safe_error

_SSR_PATTERNS = [
    # rollingUsage: $R[N]={usagePercent:...,resetInSec:...} (pct first, reset first)
    (r"rollingUsage:\$R\[\d+\]=\{[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]+\}", "rolling"),
    (r"rollingUsage:\$R\[\d+\]=\{[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]+\}", "rolling"),
    (r"weeklyUsage:\$R\[\d+\]=\{[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]+\}", "weekly"),
    (r"weeklyUsage:\$R\[\d+\]=\{[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]+\}", "weekly"),
    (r"monthlyUsage:\$R\[\d+\]=\{[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]+\}", "monthly"),
    (r"monthlyUsage:\$R\[\d+\]=\{[^}]*resetInSec:(-?\d+(?:\.\d+)?)[^}]*usagePercent:(-?\d+(?:\.\d+)?)[^}]+\}", "monthly"),
]

_HTML_LABEL_MAP = {
    "rolling": "5-hour window",
    "weekly": "Weekly",
    "monthly": "Monthly",
}

_USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Gecko/20100101 Firefox/148.0"


def _parse_ssr(html: str) -> dict[str, dict] | None:
    windows: dict[str, dict] = {}
    for pattern, window_key in _SSR_PATTERNS:
        m = re.search(pattern, html)
        if m:
            pct = float(m.group(1))
            reset = float(m.group(2))
            if window_key not in windows:
                now = time.time()
                windows[window_key] = {
                    "usagePercent": max(0, pct),
                    "resetInSec": max(0, reset),
                    "reset_at": datetime.fromtimestamp(now + max(0, reset), tz=timezone.utc).isoformat(),
                }
    return windows if windows else None


def _parse_html_fallback(html: str) -> dict[str, dict] | None:
    windows: dict[str, dict] = {}
    parts = html.split('data-slot="usage-item"')
    if len(parts) < 2:
        return None

    for part in parts[1:]:
        label_m = re.search(r'data-slot="usage-label">([^<]+)<', part)
        if not label_m:
            continue
        label = label_m.group(1).lower().strip()

        pct_m = re.search(r'data-slot="usage-value">[^0-9]*(\d+(?:\.\d+)?)', part)
        if not pct_m:
            continue
        pct = max(0, float(pct_m.group(1)))
        reset = 0
        reset_m = re.search(r'data-slot="(reset-time|reset-now)"', part)
        if reset_m and reset_m.group(1) == "reset-now":
            reset = 0
        else:
            time_text_m = re.search(r'data-slot="reset-time">([\s\S]*?)</span>', part)
            if time_text_m:
                text = time_text_m.group(1).lower()
                text = re.sub(r"resets in\s*", "", text)
                days = re.search(r"(\d+(?:\.\d+)?)\s*days?", text)
                hours = re.search(r"(\d+(?:\.\d+)?)\s*hours?", text)
                minutes = re.search(r"(\d+(?:\.\d+)?)\s*minutes?", text)
                seconds = re.search(r"(\d+(?:\.\d+)?)\s*seconds?", text)
                reset = (
                    (float(days.group(1)) * 86400 if days else 0)
                    + (float(hours.group(1)) * 3600 if hours else 0)
                    + (float(minutes.group(1)) * 60 if minutes else 0)
                    + (float(seconds.group(1)) if seconds else 0)
                )
                if reset == 0 and text.strip() in ("now", "resets now", "reset now"):
                    reset = 0

        key = None
        if "rolling" in label:
            key = "rolling"
        elif "weekly" in label:
            key = "weekly"
        elif "monthly" in label:
            key = "monthly"
        if key and key not in windows:
            now = time.time()
            windows[key] = {
                "usagePercent": pct,
                "resetInSec": reset,
                "reset_at": datetime.fromtimestamp(now + reset, tz=timezone.utc).isoformat(),
            }
    return windows if windows else None


def normalize(windows: dict[str, dict]) -> dict:
    order = ["rolling", "weekly", "monthly"]
    limits = []
    for key in order:
        w = windows.get(key)
        if not w:
            continue
        reset_at = w.get("reset_at")
        pct = w.get("usagePercent", 0)
        limits.append({
            "label": _HTML_LABEL_MAP.get(key, key),
            "pct": pct,
            "remaining": 100 - pct,
            "reset_at": reset_at,
        })
    return {"limits": limits}


async def fetch() -> dict:
    ws = config.OC_GO_WORKSPACE_ID
    cookie = config.OC_GO_AUTH_COOKIE
    if not ws or not cookie:
        return {"ok": False, "error": "OC_GO not configured — set WORKSPACE_ID and AUTH_COOKIE"}

    url = f"https://opencode.ai/workspace/{ws}/go"
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html",
        "Cookie": f"auth={cookie}",
    }

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(url, headers=headers, follow_redirects=True)
                if resp.status_code == 401 or resp.status_code == 403:
                    return {"ok": False, "error": "OC_Go auth failed — cookie expired"}
                resp.raise_for_status()
                html = resp.text
                windows = _parse_ssr(html)
                if not windows:
                    windows = _parse_html_fallback(html)
                if not windows:
                    return {"ok": False, "error": "Could not parse Go dashboard usage data"}
                return {"ok": True, **normalize(windows)}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code < 500:
                return {"ok": False, "error": f"OC_Go HTTP {exc.response.status_code}"}
            last_exc = exc
        except httpx.RequestError as exc:
            last_exc = exc
        if attempt + 1 < 3:
            import asyncio
            await asyncio.sleep(1.0)

    return {"ok": False, "error": safe_error("OC_Go", last_exc)}
