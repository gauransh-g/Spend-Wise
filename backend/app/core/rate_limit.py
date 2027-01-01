"""Small in-memory sliding-window limiter. Counts are per process, which suits a single instance;
move this to Redis before running several."""
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException

from app.core.config import settings

_hits: dict[str, deque] = defaultdict(deque)
_lock = Lock()


def check_rate(key: str, limit: int, window_seconds: int) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    now = time.monotonic()
    with _lock:
        if len(_hits) > 10_000:  # bound memory: drop keys idle for over a day
            for k in [k for k, q in _hits.items() if not q or now - q[-1] > 86_400]:
                del _hits[k]
        hits = _hits[key]
        while hits and now - hits[0] > window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            retry = int(window_seconds - (now - hits[0])) + 1
            raise HTTPException(429, "Too many requests. Please wait and try again.", headers={"Retry-After": str(retry)})
        hits.append(now)
