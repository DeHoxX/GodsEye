"""Async EventBus for non-blocking fan-out of events, descriptions, and source status."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

BusSubscriber = Callable[[str, dict[str, Any]], Awaitable[None]]


class EventBus:
    """In-process bounded async pub/sub bus bridging worker threads to async consumers."""

    def __init__(self, max_queue_size: int = 512) -> None:
        self._queue: asyncio.Queue[tuple[str, dict[str, Any]]] | None = None
        self._max_queue_size = max_queue_size
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: list[BusSubscriber] = []
        self._ws_queues: set[asyncio.Queue[dict[str, Any]]] = set()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if self._queue is None:
            self._queue = asyncio.Queue(maxsize=self._max_queue_size)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._dispatch_loop(), name="godseye-eventbus")

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None

    def subscribe(self, handler: BusSubscriber) -> None:
        self._subscribers.append(handler)

    def register_ws_client(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        self._ws_queues.add(q)
        return q

    def unregister_ws_client(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._ws_queues.discard(q)

    async def publish(self, kind: str, payload: dict[str, Any]) -> None:
        """Publish an envelope on the event loop without stalling if full."""
        if self._queue is None:
            return
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        await self._queue.put((kind, payload))

    def publish_threadsafe(self, kind: str, payload: dict[str, Any]) -> None:
        """Schedule a publish from a capture or perception OS thread without blocking."""
        if self._loop is None or self._queue is None or self._loop.is_closed():
            return

        def _enqueue() -> None:
            assert self._queue is not None
            if self._queue.full():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                self._queue.put_nowait((kind, payload))
            except asyncio.QueueFull:
                pass

        try:
            self._loop.call_soon_threadsafe(_enqueue)
        except RuntimeError:
            pass

    async def _dispatch_loop(self) -> None:
        assert self._queue is not None
        while True:
            kind, payload = await self._queue.get()
            envelope = {"kind": kind, "payload": payload}

            for handler in self._subscribers:
                try:
                    await handler(kind, payload)
                except Exception as exc:
                    logger.exception("EventBus subscriber error (%s): %s", kind, exc)

            for ws_q in list(self._ws_queues):
                if ws_q.full():
                    try:
                        ws_q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    ws_q.put_nowait(envelope)
                except asyncio.QueueFull:
                    pass
