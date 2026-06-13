import logging

log = logging.getLogger("bay-panel.sources")


def safe_error(name: str, exc: BaseException) -> str:
    log.warning("%s source failed: %r", name, exc)
    text = str(exc).lower()
    if "timeout" in text or "timed out" in text:
        return f"{name} timed out"
    if "connection" in text or "resolve" in text or "unreachable" in text or "name or service" in text:
        return f"{name} unreachable"
    return f"{name} unavailable"
