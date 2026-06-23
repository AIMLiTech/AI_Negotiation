from fastapi import WebSocket
from typing import Dict, List

class ConnectionManager:
    def __init__(self):
        # Dictionary mapping negotiation_id to a list of connected WebSockets
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, negotiation_id: int):
        await websocket.accept()
        if negotiation_id not in self.active_connections:
            self.active_connections[negotiation_id] = []
        self.active_connections[negotiation_id].append(websocket)

    def disconnect(self, websocket: WebSocket, negotiation_id: int):
        if negotiation_id in self.active_connections:
            if websocket in self.active_connections[negotiation_id]:
                self.active_connections[negotiation_id].remove(websocket)
            if not self.active_connections[negotiation_id]:
                del self.active_connections[negotiation_id]

    async def send_personal_message(self, message: dict, websocket: WebSocket):
        try:
            await websocket.send_json(message)
        except Exception:
            pass

    async def broadcast(self, message: dict, negotiation_id: int):
        if negotiation_id in self.active_connections:
            # Use list copy to avoid mutation during iteration if disconnect is called
            for connection in list(self.active_connections[negotiation_id]):
                try:
                    await connection.send_json(message)
                except Exception:
                    self.disconnect(connection, negotiation_id)

manager = ConnectionManager()
