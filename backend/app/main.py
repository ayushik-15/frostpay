from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from . import bookings, db, mqtt_worker
from .config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.open_pool()
    mqtt_worker.start()
    yield
    mqtt_worker.stop()
    db.close_pool()


app = FastAPI(title="FrostPay API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(bookings.router)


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
