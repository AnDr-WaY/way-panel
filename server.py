from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import config
from sources import calendar, todoist, zai_quota, opencode_go

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bay-panel")

STATE: dict = {"data": None, "updated_at": None, "refreshing": False}
REFRESH_LOCK = asyncio.Lock()


async def refresh() -> None:
    if STATE["refreshing"]:
        return
    async with REFRESH_LOCK:
        STATE["refreshing"] = True
        try:
            todoist_data, calendar_data, zai_data, go_data = await asyncio.gather(
                todoist.fetch(), calendar.fetch(), zai_quota.fetch(), opencode_go.fetch()
            )
            STATE["data"] = {
                "calendar": calendar_data,
                "todoist": todoist_data,
                "zai_quota": zai_data,
                "opencode_go": go_data,
            }
            STATE["updated_at"] = datetime.now(timezone.utc).isoformat()
            log.info("refresh complete")
        except Exception:
            log.exception("refresh failed")
        finally:
            STATE["refreshing"] = False


async def refresh_loop() -> None:
    while True:
        await refresh()
        await asyncio.sleep(config.REFRESH_INTERVAL)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(refresh_loop())
    log.info("bay-panel starting on http://%s:%d", config.HOST, config.PORT)
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="Bay Panel", lifespan=lifespan)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _check_auth(request: Request, x_panel_token: str | None = Header(default=None)):
    if not config.AUTH_TOKEN:
        return
    token = x_panel_token or request.query_params.get("token")
    if token != config.AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="unauthorized")


@app.get("/api/data", dependencies=[Depends(_check_auth)])
async def get_data() -> dict:
    if STATE["data"] is None:
        await refresh()
    return {
        "data": STATE["data"],
        "updated_at": STATE["updated_at"],
        "refreshing": STATE["refreshing"],
        "refresh_interval": config.REFRESH_INTERVAL,
    }


@app.get("/api/refresh", dependencies=[Depends(_check_auth)])
async def trigger_refresh() -> dict:
    await refresh()
    return {
        "data": STATE["data"],
        "updated_at": STATE["updated_at"],
        "refreshing": STATE["refreshing"],
    }


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host=config.HOST, port=config.PORT, reload=False)
