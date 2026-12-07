"""Real-time delivery: open WebSocket connections per user.

REST handlers run in worker threads; `publish` hands events to the event loop that owns the
sockets with call_soon_threadsafe. One process only — running several server processes
would need a shared broker (Redis/Postgres LISTEN) here; Quanta runs one process per lab.
"""

import asyncio
import threading


class Hub:
    def __init__(self) -> None:
        self._conns: dict[int, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
        self._lock = threading.Lock()

    def connect(self, user_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._conns.setdefault(user_id, set()).add((asyncio.get_running_loop(), q))
        return q

    def disconnect(self, user_id: int, q: asyncio.Queue) -> None:
        with self._lock:
            conns = self._conns.get(user_id, set())
            for item in [c for c in conns if c[1] is q]:
                conns.discard(item)
            if not conns:
                self._conns.pop(user_id, None)

    def online(self, user_id: int) -> bool:
        with self._lock:
            return bool(self._conns.get(user_id))

    def online_users(self) -> set[int]:
        with self._lock:
            return set(self._conns)

    def publish(self, user_ids, event: dict) -> None:
        with self._lock:
            targets = [c for uid in set(user_ids) for c in self._conns.get(uid, ())]
        for loop, q in targets:
            try:
                loop.call_soon_threadsafe(_put, q, event)
            except RuntimeError:  # loop already closed (client gone)
                pass


def _put(q: asyncio.Queue, event: dict) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:  # a stuck client must not grow memory forever
        pass
