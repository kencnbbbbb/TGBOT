"""Process-local staff credentials and sessions for the single-worker demo."""

from collections import defaultdict, deque
from threading import RLock
import time, secrets
from backend.store import Problem


class Access:
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}
        self.attempts = defaultdict(deque)

    def limit(self, key, maximum, seconds):
        with self.lock:
            now = time.monotonic()
            events = self.attempts[key]
            while events and events[0] <= now - seconds:
                events.popleft()
            if len(events) >= maximum:
                raise Problem("Слишком много попыток. Попробуйте позже", 429)
            events.append(now)

    def identify(self, slug, admin, buyer):
        with self.lock:
            key = (slug, admin)
            session = self.sessions.get(key)
            if session:
                role, owner, expires = session
                if expires <= time.monotonic():
                    self.sessions.pop(key, None)
                elif owner == buyer:
                    return role
            return False

    def logout(self, slug, admin):
        with self.lock:
            self.sessions.pop((slug, admin), None)

    def login(self, slug, keys, provided, admin, buyer, ip):
        self.limit((slug, ip, "login"), 6, 60)
        if not isinstance(provided, str):
            raise Problem("Неверный код продавца", 403)
        role = next(
            (
                r
                for r, k in keys.items()
                if secrets.compare_digest(provided.encode(), k.encode())
            ),
            None,
        )
        if not role:
            raise Problem("Неверный код продавца", 403)
        with self.lock:
            now = time.monotonic()
            self.sessions = {
                key: value for key, value in self.sessions.items() if value[2] > now
            }
            self.logout(slug, admin)
            token = secrets.token_urlsafe(32)
            self.sessions[(slug, token)] = (role, buyer, now + 28800)
            return token, role
