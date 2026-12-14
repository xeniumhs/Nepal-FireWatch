"""Small process-local controls for protecting the shared FIRMS API key."""

import math
import threading
import time
from collections import deque


class SlidingWindowLimiter:
    """Limit total fetch starts across sessions in one app process."""

    def __init__(self, limit, window_seconds):
        if limit < 1 or window_seconds <= 0:
            raise ValueError("Rate-limit count and window must be positive.")
        self.limit = limit
        self.window_seconds = window_seconds
        self._events = deque()
        self._lock = threading.Lock()

    def acquire(self, now=None):
        """Return (allowed, retry_after_seconds) using a monotonic clock."""
        now = time.monotonic() if now is None else now
        with self._lock:
            while self._events and now - self._events[0] >= self.window_seconds:
                self._events.popleft()
            if len(self._events) >= self.limit:
                wait = self.window_seconds - (now - self._events[0])
                return False, max(1, math.ceil(wait))
            self._events.append(now)
            return True, 0
