"""In-process sliding-window limiter (single-process MVP; the window resets on restart)."""
import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def _prune(self, key: str, window: float) -> deque:
        queue = self.hits[key]
        cutoff = self.clock() - window
        while queue and queue[0] <= cutoff:
            queue.popleft()
        if not queue:
            self.hits.pop(key, None)
        return queue

    def retry_after(self, key: str, limit: int, window: float) -> int:
        """Seconds until `key` may try again; 0 when it is under the limit."""
        with self.lock:
            queue = self._prune(key, window)
            if len(queue) < limit:
                return 0
            return max(1, int(queue[0] + window - self.clock()) + 1)

    def hit(self, key: str, window: float) -> None:
        with self.lock:
            self._prune(key, window)
            self.hits[key].append(self.clock())

    def reset(self, key: str) -> None:
        with self.lock:
            self.hits.pop(key, None)
