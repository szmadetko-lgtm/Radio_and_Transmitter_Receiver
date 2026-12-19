from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import json

BASE = Path(__file__).parent
app = FastAPI(title="SIGNAL STATION")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

rooms: dict[str, set[WebSocket]] = {}

@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html")

@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(BASE / "static" / "manifest.webmanifest", media_type="application/manifest+json")

@app.websocket("/ws/{room}")
async def websocket_room(ws: WebSocket, room: str):
    room = room.strip()[:48] or "general"
    await ws.accept()
    rooms.setdefault(room, set()).add(ws)
    try:
        await ws.send_text(json.dumps({"type": "system", "text": f"Połączono z pokojem: {room}"}))
        while True:
            raw = await ws.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if payload.get("type") != "message":
                continue
            message = {
                "type": "message",
                "text": str(payload.get("text", ""))[:1000],
                "sender": str(payload.get("sender", "Gość"))[:32],
                "time": str(payload.get("time", ""))[:40],
                "room": room,
            }
            for peer in list(rooms.get(room, set())):
                if peer is not ws:
                    try:
                        await peer.send_text(json.dumps(message))
                    except Exception:
                        rooms[room].discard(peer)
    except WebSocketDisconnect:
        pass
    finally:
        rooms.get(room, set()).discard(ws)
        if not rooms.get(room):
            rooms.pop(room, None)
