"""In-process WebSocket hub.

Messages are always saved through the REST API first; the hub only *pushes* events
(new message, edit, delete, read receipt, notification) to the browsers of the
people allowed to see them. If a browser is not connected it simply loads the
data next time, so nothing is lost.

Designed for a single backend process (one office PC). Running several worker
processes would need a shared broker such as Redis.
"""
import asyncio
import logging
from dataclasses import dataclass, field

from fastapi import WebSocket

logger = logging.getLogger("coreteam360.ws")


@dataclass(eq=False)
class Connection:
    ws: WebSocket
    user_id: int
    session_id: int
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Hub:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.connections: set[Connection] = set()

    async def add(self, conn: Connection) -> None:
        self.loop = asyncio.get_running_loop()
        self.connections.add(conn)

    def remove(self, conn: Connection) -> None:
        self.connections.discard(conn)

    def online_user_ids(self) -> set[int]:
        return {c.user_id for c in self.connections}

    async def _send(self, conn: Connection, data: dict) -> None:
        try:
            async with conn.lock:
                await conn.ws.send_json(data)
        except Exception:  # connection already gone
            self.remove(conn)

    async def _broadcast(self, data: dict, user_ids: set[int]) -> None:
        targets = [c for c in list(self.connections) if c.user_id in user_ids]
        await asyncio.gather(*(self._send(c, data) for c in targets), return_exceptions=True)

    def publish(self, data: dict, user_ids: set[int] | list[int]) -> None:
        """Send an event to every open connection of these users. Safe to call from
        normal (threaded) request handlers; never raises."""
        loop = self.loop
        ids = set(user_ids)
        if loop is None or not ids or not self.connections or loop.is_closed():
            return
        try:
            coro = self._broadcast(data, ids)
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                loop.create_task(coro)
            else:
                asyncio.run_coroutine_threadsafe(coro, loop)
        except Exception:
            logger.exception("Could not publish realtime event")

    def drop_session(self, session_id: int) -> None:
        """Close live connections of a session that was logged out or revoked."""
        loop = self.loop
        if loop is None:
            return
        for conn in [c for c in self.connections if c.session_id == session_id]:
            self.remove(conn)
            asyncio.run_coroutine_threadsafe(conn.ws.close(code=4401), loop)


hub = Hub()
