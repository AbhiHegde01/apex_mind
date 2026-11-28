"""Event bus: every agent step is persisted to run_log and streamed to live WebSocket subscribers."""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Any

from . import db


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, run_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self._subs[run_id].add(q)
        return q

    def unsubscribe(self, run_id: str, q: asyncio.Queue) -> None:
        self._subs[run_id].discard(q)

    async def emit(self, run_id: str, agent: str, type_: str, message: str = "", data: Any = None) -> dict:
        ev = {"run_id": run_id, "ts": time.time(), "agent": agent, "type": type_, "message": message, "data": data}
        try:
            await asyncio.to_thread(
                db.execute,
                "INSERT INTO run_log(run_id, ts, agent, type, message, data) VALUES (?,?,?,?,?,?)",
                (run_id, ev["ts"], agent, type_, message, db.dumps(data) if data is not None else None),
            )
        except Exception:
            pass
        for q in list(self._subs.get(run_id, ())):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass
        return ev


bus = EventBus()


class AgentCtx:
    """Small helper handed to each agent so it can narrate what it is doing."""

    def __init__(self, run_id: str, agent: str) -> None:
        self.run_id = run_id
        self.agent = agent

    async def log(self, message: str, **data: Any) -> None:
        await bus.emit(self.run_id, self.agent, "log", message, data or None)

    async def think(self, message: str) -> None:
        await bus.emit(self.run_id, self.agent, "thought", message)

    async def url(self, url: str, title: str = "", status: str = "reading") -> None:
        await bus.emit(self.run_id, self.agent, "url", title or url, {"url": url, "status": status})

    async def metric(self, **metrics: Any) -> None:
        await bus.emit(self.run_id, self.agent, "metric", "", metrics)

    async def screenshot(self, url: str, image_b64: str, title: str = "") -> None:
        await bus.emit(self.run_id, self.agent, "screenshot", title or url, {"url": url, "image": image_b64})

    async def start(self, message: str) -> None:
        await bus.emit(self.run_id, self.agent, "start", message)

    async def done(self, message: str, **data: Any) -> None:
        await bus.emit(self.run_id, self.agent, "done", message, data or None)

    async def error(self, message: str) -> None:
        await bus.emit(self.run_id, self.agent, "error", message)
