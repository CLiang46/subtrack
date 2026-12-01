"""In-memory sliding-window rate limiter (per key, e.g. client IP)."""
import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, q: deque, now: float):
        while q and q[0] <= now - self.window:
            q.popleft()

    def allow(self, key: str, now: float | None = None) -> bool:
        """Record a hit; False if the key has exceeded its quota."""
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits[key]
            self._prune(q, now)
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def is_limited(self, key: str, now: float | None = None) -> bool:
        """True if the key is at its quota (does not record a hit)."""
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits[key]
            self._prune(q, now)
            return len(q) >= self.limit

    def retry_after(self, key: str, now: float | None = None) -> int:
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits[key]
            self._prune(q, now)
            return int(q[0] + self.window - now) + 1 if q else 0
