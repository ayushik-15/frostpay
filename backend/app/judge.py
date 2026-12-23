"""Milestone 4: the judge.

After every stored reading we look at the current run of readings above the SLA.
Once a run lasts BREACH_SECONDS, every active booking gets one final verdict:
  operator fault -> automatic pro-rata refund
  user fault     -> no refund, the farmer is alerted
Only signed, hash-chained readings are ever judged (they are verified before storage).
"""
import logging
import math
import secrets
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi import APIRouter, HTTPException

from . import db, live
from .config import settings

log = logging.getLogger("uvicorn.error")
router = APIRouter()

UNLOCK_GRACE_S = 900  # an unlock up to 15 min before the breach still counts as "the farmer's door"
_executor = ThreadPoolExecutor(max_workers=2)
_locks = {}


# ---------- pure decision logic (unit tested) ----------

def breach_window(readings, sla):
    """readings newest first. The unbroken run above the SLA that ends at the newest reading."""
    run = []
    for r in readings:
        if float(r["temp"]) > sla:
            run.append(r)
        else:
            break
    return run


def decide(window, start_ts, unlock_epochs, need_seconds):
    """window newest first. Returns None until the breach is sustained, else (kind, reason, seconds)."""
    w = [r for r in window if r["ts"] >= start_ts]  # only time the produce was actually booked in
    if not w:
        return None
    seconds = w[0]["ts"] - w[-1]["ts"]
    if seconds < need_seconds:
        return None
    if any(not r["mains_ok"] for r in w):
        return "operator", "Mains power was cut during the breach", seconds
    door_open = any(r["door_open"] for r in w)
    opened_by_farmer = any(w[-1]["ts"] - UNLOCK_GRACE_S <= t <= w[0]["ts"] for t in unlock_epochs)
    if door_open and opened_by_farmer:
        return "user", "Door was left open after the farmer's OTP unlock", seconds
    if door_open:
        return "operator", "Door was open with no farmer unlock: access control failed", seconds
    return "operator", "Temperature rose above the SLA with door closed and power on: cooling failure", seconds


def refund_paise(booking, seconds):
    hours = max(1, math.ceil(seconds / 3600))  # billed per started hour, same as the booking
    return min(booking["amount_paise"], booking["crates"] * booking["rate_paise"] * hours)


# ---------- evaluation ----------

def submit(chamber_id):
    _executor.submit(evaluate, chamber_id)


def evaluate(chamber_id):
    lock = _locks.setdefault(chamber_id, threading.Lock())
    if not lock.acquire(blocking=False):
        return  # the next reading (3 s later) will evaluate again
    try:
        _evaluate(chamber_id)
    except Exception:
        log.exception("judge failed for %s", chamber_id)
    finally:
        lock.release()


def _evaluate(chamber_id):
    need = settings.breach_seconds
    limit = max(200, need // 3 * 2 + 100)  # readings arrive every ~3 s
    with db.pool.connection() as conn:
        sla = float(conn.execute("select sla_max_c from chambers where id=%s",
                                 (chamber_id,)).fetchone()["sla_max_c"])
        readings = conn.execute(
            "select epoch, seq, ts, temp, door_open, mains_ok from telemetry "
            "where chamber_id=%s order by epoch desc, seq desc limit %s",
            (chamber_id, limit)).fetchall()
        window = breach_window(readings, sla)
        bookings = conn.execute(
            "select id, crates, hours, rate_paise, amount_paise, "
            "extract(epoch from starts_at)::bigint as start_ts from bookings "
            "where chamber_id=%s and status='active' and verdict is null "
            "and starts_at <= now() and ends_at >= now()", (chamber_id,)).fetchall() if window else []

    seconds = window[0]["ts"] - window[-1]["ts"] if window else 0
    breach = {"chamber_id": chamber_id, "active": bool(window), "seconds": seconds,
              "needed": need, "sla": sla}
    live.chamber(chamber_id)["breach"] = breach
    live.publish("breach", breach)

    for b in bookings:
        with db.pool.connection() as conn:
            unlocks = [r["t"] for r in conn.execute(
                "select extract(epoch from acked_at)::bigint as t from unlock_events "
                "where booking_id=%s and acked_at is not null", (b["id"],)).fetchall()]
        ruling = decide(window, b["start_ts"], unlocks, need)
        if ruling:
            rule(chamber_id, b, window[0]["seq"], *ruling)


def rule(chamber_id, booking, seq, kind, reason, seconds):
    with db.pool.connection() as conn:
        # claiming the verdict first makes this idempotent: only one caller ever gets past this
        claimed = conn.execute("update bookings set verdict=%s where id=%s and verdict is null "
                               "returning id", (kind, booking["id"])).fetchone()
        if not claimed:
            return
        conn.execute("insert into fault_events (booking_id, chamber_id, kind, reason, telemetry_seq) "
                     "values (%s,%s,%s,%s,%s)", (booking["id"], chamber_id, kind, reason, seq))
        refund = 0
        if kind == "operator":
            refund = refund_paise(booking, seconds)
            conn.execute("insert into refunds (booking_id, amount_paise, status) values (%s,%s,'pending') "
                         "on conflict (booking_id) do nothing", (booking["id"], refund))
    log.info("verdict %s for booking %s: %s", kind, booking["id"], reason)
    live.publish("verdict", {"booking_id": booking["id"], "chamber_id": chamber_id, "kind": kind,
                             "reason": reason, "seconds": seconds, "refund_paise": refund,
                             "telemetry_seq": seq})
    if kind == "operator":
        issue_refund(booking["id"])


def razorpay_refund(payment_id, amount, booking_id):
    if (not payment_id or payment_id.startswith("pay_mock_")
            or settings.razorpay_mock_mode or not settings.razorpay_key_id):
        return f"rfnd_mock_{secrets.token_hex(7)}"
    res = httpx.post(
        f"https://api.razorpay.com/v1/payments/{payment_id}/refund",
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        json={"amount": amount, "speed": "normal", "receipt": str(booking_id),
              "notes": {"reason": "ColdEscrow automatic refund: operator fault"}},
        timeout=15)
    res.raise_for_status()
    return res.json()["id"]


def issue_refund(booking_id):
    with db.pool.connection() as conn:
        # only a 'pending' or 'failed' refund can be taken, so two threads never both call Razorpay
        row = conn.execute("update refunds set status='processing' where booking_id=%s "
                           "and status in ('pending','failed') returning amount_paise",
                           (booking_id,)).fetchone()
        if not row:
            return None
        payment_id = conn.execute("select razorpay_payment_id from bookings where id=%s",
                                  (booking_id,)).fetchone()["razorpay_payment_id"]
    try:
        refund_id, status = razorpay_refund(payment_id, row["amount_paise"], booking_id), "processed"
    except Exception:
        log.exception("refund failed for booking %s", booking_id)
        refund_id, status = None, "failed"
    with db.pool.connection() as conn:
        conn.execute("update refunds set status=%s, razorpay_refund_id=%s where booking_id=%s",
                     (status, refund_id, booking_id))
    live.publish("refund", {"booking_id": booking_id, "status": status,
                            "amount_paise": row["amount_paise"], "refund_id": refund_id})
    return status


# ---------- read APIs for the frontend ----------

@router.get("/api/chambers/{chamber_id}/bookings")
def chamber_bookings(chamber_id: str):
    with db.pool.connection() as conn:
        return conn.execute(
            "select b.id, b.farmer_name, b.crates, b.hours, b.amount_paise, b.status, b.verdict, "
            "b.starts_at, b.ends_at, b.created_at, r.amount_paise as refund_paise, "
            "r.status as refund_status, r.razorpay_refund_id "
            "from bookings b left join refunds r on r.booking_id=b.id "
            "where b.chamber_id=%s order by b.created_at desc limit 30", (chamber_id,)).fetchall()


@router.get("/api/chambers/{chamber_id}/events")
def chamber_events(chamber_id: str):
    with db.pool.connection() as conn:
        return conn.execute(
            "select f.id, f.booking_id, f.kind, f.reason, f.telemetry_seq, f.detected_at, "
            "b.farmer_name from fault_events f left join bookings b on b.id=f.booking_id "
            "where f.chamber_id=%s order by f.id desc limit 30", (chamber_id,)).fetchall()


@router.get("/api/bookings/{booking_id}/outcome")
def outcome(booking_id: uuid.UUID):
    with db.pool.connection() as conn:
        booking = conn.execute("select verdict from bookings where id=%s", (booking_id,)).fetchone()
        if not booking:
            raise HTTPException(404, "Booking not found")
        fault = conn.execute("select kind, reason, telemetry_seq, detected_at from fault_events "
                             "where booking_id=%s order by id desc limit 1", (booking_id,)).fetchone()
        refund = conn.execute("select amount_paise, status, razorpay_refund_id from refunds "
                              "where booking_id=%s", (booking_id,)).fetchone()
    return {"verdict": booking["verdict"], "fault": fault, "refund": refund}


@router.post("/api/refunds/{booking_id}/retry")
def retry_refund(booking_id: uuid.UUID):
    status = issue_refund(booking_id)
    if status is None:
        raise HTTPException(409, "No failed or pending refund for this booking")
    return {"status": status}


@router.get("/api/chambers/{chamber_id}/chain")
def chain(chamber_id: str, limit: int = 200, epoch: int | None = None):
    """Raw chained readings, oldest first. Numbers are strings so the browser can rebuild each hash exactly."""
    with db.pool.connection() as conn:
        if epoch is None:
            row = conn.execute("select max(epoch) as e from telemetry where chamber_id=%s",
                               (chamber_id,)).fetchone()
            epoch = row["e"]
        if epoch is None:
            return {"chamber_id": chamber_id, "epoch": None, "readings": []}
        rows = conn.execute(
            "select epoch, seq, ts, temp, humidity, door_open, mains_ok, prev_hash, hash "
            "from telemetry where chamber_id=%s and epoch=%s order by seq desc limit %s",
            (chamber_id, epoch, min(limit, 500))).fetchall()
    readings = [{"epoch": r["epoch"], "seq": r["seq"], "ts": r["ts"],
                 "temp": f"{r['temp']:.1f}", "humidity": f"{r['humidity']:.1f}",
                 "door_open": int(r["door_open"]), "mains_ok": int(r["mains_ok"]),
                 "prev_hash": r["prev_hash"], "hash": r["hash"]} for r in reversed(rows)]
    return {"chamber_id": chamber_id, "epoch": epoch, "readings": readings}
