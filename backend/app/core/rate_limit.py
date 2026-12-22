"""Small process-local rate limiter for API request paths."""
from collections import deque
from math import ceil
from threading import Lock
from time import monotonic
from typing import Callable, Deque, Dict, Optional


class InMemoryRateLimiter:
    """Track request timestamps per client within a rolling time window."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if max_requests < 1 or window_seconds < 1:
            raise ValueError("Rate-limit values must be positive")

        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._requests: Dict[str, Deque[float]] = {}
        self._next_cleanup = 0.0
        self._lock = Lock()

    def retry_after(self, client_key: str) -> Optional[int]:
        """Return retry delay when limited; otherwise record and allow the request."""
        now = self._clock()
        cutoff = now - self.window_seconds

        with self._lock:
            if now >= self._next_cleanup:
                self._remove_expired(cutoff)
                self._next_cleanup = now + self.window_seconds

            timestamps = self._requests.setdefault(client_key, deque())
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self.max_requests:
                return max(1, ceil(self.window_seconds - (now - timestamps[0])))

            timestamps.append(now)
            return None

    def _remove_expired(self, cutoff: float) -> None:
        for client_key, timestamps in list(self._requests.items()):
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if not timestamps:
                del self._requests[client_key]
