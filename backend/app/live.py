
import asyncio
import json

loop = None      
clients = set() 
state = {}      


def set_loop(event_loop):
    global loop
    loop = event_loop


def chamber(chamber_id):
    return state.setdefault(chamber_id, {})


async def _send_all(text):
    for ws in list(clients):
        try:
            await ws.send_text(text)
        except Exception:
            clients.discard(ws)


def publish(event_type, data):
    if loop is None or not loop.is_running():
        return
    message = json.dumps({"type": event_type, "data": data}, default=str)
    asyncio.run_coroutine_threadsafe(_send_all(message), loop)


def snapshot():
    return json.dumps({"type": "snapshot", "data": state}, default=str)
