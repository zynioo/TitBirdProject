import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Tuple


class SlidingWindowRateLimiter:
    """
    Prosty, watkowo bezpieczny limiter liczby zadan w oknie czasowym.
    Chroni przed atakami brute-force na logowanie oraz masowa rejestracja.
    """

    def __init__(self, max_attempts: int, window_seconds: int):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, queue: Deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while queue and queue[0] <= cutoff:
            queue.popleft()

    def is_blocked(self, key: str) -> Tuple[bool, int]:
        """Sprawdza czy klucz przekroczyl limit. Zwraca (czy_zablokowany, retry_after_sekundy)."""
        now = time.monotonic()
        with self._lock:
            queue = self._attempts[key]
            self._prune(queue, now)
            if len(queue) >= self.max_attempts:
                retry_after = max(1, int(self.window_seconds - (now - queue[0])) + 1)
                return True, retry_after
            return False, 0

    def record_attempt(self, key: str) -> Tuple[bool, int]:
        """Rejestruje probe i zwraca czy limit zostal osiagniety lub przekroczony."""
        now = time.monotonic()
        with self._lock:
            queue = self._attempts[key]
            self._prune(queue, now)
            queue.append(now)
            if len(queue) > self.max_attempts:
                retry_after = max(1, int(self.window_seconds - (now - queue[0])) + 1)
                return True, retry_after
            return False, 0

    def reset(self, key: str) -> None:
        """Czysci historie prob (np. po poprawnym logowaniu)."""
        with self._lock:
            self._attempts.pop(key, None)

    def clear_all(self) -> None:
        """Czysci caly stan limitera (uzywane w testach automatycznych)."""
        with self._lock:
            self._attempts.clear()


# Maks. 5 nieudanych prob logowania na (IP, login) w ciagu 60 s
login_user_limiter = SlidingWindowRateLimiter(max_attempts=5, window_seconds=60)
# Maks. 20 nieudanych prob logowania na samo IP w ciagu 60 s (ochrona przed password spraying)
login_ip_limiter = SlidingWindowRateLimiter(max_attempts=20, window_seconds=60)
# Maks. 10 prob rejestracji na IP w ciagu 60 s
register_ip_limiter = SlidingWindowRateLimiter(max_attempts=10, window_seconds=60)
