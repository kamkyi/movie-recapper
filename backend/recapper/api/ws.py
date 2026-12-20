import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from recapper.jobs.events import bus

router = APIRouter()


@router.websocket("/ws")
async def events(ws: WebSocket) -> None:
    """Live job and step progress for the dashboard."""
    from recapper.main import host_allowed, origin_allowed
    if not host_allowed(ws.headers.get("host")) or not origin_allowed(ws.headers.get("origin")):
        await ws.close(code=1008)
        return
    await ws.accept()
    q = bus.subscribe()
    try:
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=20)
            except asyncio.TimeoutError:
                event = {"type": "ping"}
            await ws.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q)
