import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from . import bookings, db, judge, live, mqtt_worker
from .config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    live.set_loop(asyncio.get_running_loop())
    db.open_pool()
    judge.start()
    mqtt_worker.start()
    yield
    mqtt_worker.stop()
    judge.stop()
    db.close_pool()


app = FastAPI(title="FrostPay API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(bookings.router)
app.include_router(judge.router)


@app.websocket("/ws")
async def live_feed(websocket: WebSocket):
    await websocket.accept()
    live.clients.add(websocket)
    try:
        await websocket.send_text(live.snapshot())
        while True:
            await websocket.receive_text()  # the feed is one-way; this just detects a disconnect
    except WebSocketDisconnect:
        pass
    finally:
        live.clients.discard(websocket)


@app.get("/health")
def health():
    with db.pool.connection() as conn:
        conn.execute("select 1")
    return {
        "status": "ok",
        "service": "frostpay-api",
        "payments": "mock" if bookings.mock_mode() else "razorpay",
        "mqtt": mqtt_worker.client.is_connected(),
        "devices": mqtt_worker.device_status,
    }


@app.get("/api/chambers")
def list_chambers():
    with db.pool.connection() as conn:
        return conn.execute(
            "select id, name, sla_max_c from chambers order by id"
        ).fetchall()


@app.get("/api/chambers/{chamber_id}/readings")
def readings(chamber_id: str, limit: int = 20):
    with db.pool.connection() as conn:
        return conn.execute(
            "select * from telemetry where chamber_id=%s order by id desc limit %s",
            (chamber_id, min(limit, 200)),
        ).fetchall()
