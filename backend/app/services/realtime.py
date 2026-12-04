"""Thread-safe WebSocket manager for live inventory, order, and alert broadcasts."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import WebSocket

from app.core.security import utcnow


class RealtimeConnectionManager:
    """Tracks connected WebSocket clients and broadcasts JSON events safely."""

    def __init__(self) -> None:
        self._connections: dict[WebSocket, dict[str, Any]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Capture main asyncio loop so sync FastAPI handlers can push broadcasts."""
        self._loop = loop

    async def connect(
        self,
        websocket: WebSocket,
        user_id: int,
        role: str,
        subprotocol: str | None = None,
    ) -> None:
        """Accept a WebSocket connection and register user metadata."""
        await websocket.accept(subprotocol=subprotocol)
        self._loop = asyncio.get_running_loop()
        self._connections[websocket] = {"user_id": user_id, "role": role}

    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a closed WebSocket connection."""
        self._connections.pop(websocket, None)

    async def broadcast(self, event: dict[str, Any]) -> None:
        """Broadcast an event to matching connected WebSocket subscribers."""
        if not self._connections:
            return
        payload = {
            **event,
            "timestamp": event.get("timestamp") or utcnow().isoformat(),
        }
        target_user_id = event.get("target_user_id")
        target_roles: set[str] | None = (
            set(event["target_roles"]) if event.get("target_roles") else None
        )
        stale: list[WebSocket] = []
        for ws, meta in list(self._connections.items()):
            if target_user_id is not None and meta["user_id"] != target_user_id:
                if meta["role"] not in ("admin",):
                    continue
            if target_roles is not None and meta["role"] not in target_roles:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)

    def publish_from_sync(
        self,
        *,
        event_type: str,
        title: str,
        message: str,
        entity_type: str | None = None,
        entity_id: int | None = None,
        target_user_id: int | None = None,
        target_roles: list[str] | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Publish an event cleanly from a synchronous FastAPI worker thread."""
        if self._loop is None or self._loop.is_closed() or not self._connections:
            return
        event: dict[str, Any] = {
            "event_type": event_type,
            "title": title,
            "message": message,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "target_user_id": target_user_id,
            "target_roles": target_roles,
            "data": data or {},
            "timestamp": datetime.now(tz=utcnow().tzinfo).isoformat(),
        }
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(event), self._loop)
        except RuntimeError:
            pass


realtime_manager = RealtimeConnectionManager()
