"""Process-local Gemini failover shared by graph workers, never checkpointed."""

import math
import os
import re
import time
from email.utils import parsedate_to_datetime
from threading import Lock

from langchain_core.exceptions import ModelRateLimitError


class GeminiExhausted(Exception):
    """No eligible key remains for this invocation."""


def configured_keys():
    """Accept an existing single key or a comma-separated list in priority order."""
    raw = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    return list(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))


def _seconds(value):
    if not isinstance(value, str):
        return 0
    if re.fullmatch(r"\d+(?:\.\d+)?s?", value):
        delay = float(value.removesuffix("s"))
        return delay if math.isfinite(delay) else 0
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


def quota_delay(exc):
    """Read structured status and retry hints, including wrapped Google SDK errors."""
    limited = False
    delay = 0
    while exc is not None:
        response = getattr(exc, "response", None)
        if (
            isinstance(exc, ModelRateLimitError)
            or getattr(exc, "code", None) == 429
            or getattr(exc, "status_code", None) == 429
            or getattr(response, "status_code", None) == 429
            or getattr(exc, "status", None) == "RESOURCE_EXHAUSTED"
        ):
            limited = True
        headers = getattr(response, "headers", {})
        delay = max(
            delay, _seconds(headers.get("Retry-After") or headers.get("retry-after"))
        )
        body = getattr(exc, "details", None)
        if isinstance(body, dict):
            error = body.get("error", body)
            details = error.get("details") if isinstance(error, dict) else None
            if isinstance(details, list):
                for info in details:
                    if isinstance(info, dict):
                        delay = max(delay, _seconds(info.get("retryDelay")))
        exc = exc.__cause__
    return max(1, delay or 60) if limited else None


class GeminiPool:
    """Stay on a working client until rate-limited. Never hold a lock during I/O."""

    def __init__(self, clients, clock=time.monotonic):
        self._clients = clients
        self._clock = clock
        self._lock = Lock()
        self._current = 0
        self._ready_at = [0.0] * len(clients)

    def invoke(self, operation, warnings):
        tried = set()
        while len(tried) < len(self._clients):
            with self._lock:
                now = self._clock()
                for offset in range(len(self._clients)):
                    index = (self._current + offset) % len(self._clients)
                    if index not in tried and self._ready_at[index] <= now:
                        self._current = index
                        break
                else:
                    break
            tried.add(index)
            try:
                return operation(self._clients[index])
            except Exception as exc:
                delay = quota_delay(exc)
                if delay is None:
                    raise
                with self._lock:
                    self._ready_at[index] = max(
                        self._ready_at[index], self._clock() + delay
                    )
                    # A parallel request may already have moved past this client.
                    if self._current == index:
                        self._current = (index + 1) % len(self._clients)
                if len(tried) == 1:
                    warnings.append(
                        "Gemini rate limit reached. Cooling down the affected key."
                    )

        warnings.append("All Gemini keys are cooling down. Using fallback processing.")
        raise GeminiExhausted
