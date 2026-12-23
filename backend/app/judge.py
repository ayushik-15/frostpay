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
    """readings newest first. The unbroken breach run that ends at the newest reading."""
    run = []
    for r in readings:
        breaching = float(r["temp"]) > sla or not r["mains_ok"]
        # never judge unlinked readings, or join across a device restart or a gap
        if not breaching or not r["linked"]:
            break
        if run and (r["epoch"] != run[0]["epoch"] or r["seq"] != run[-1]["seq"] - 1):
            break
        run.append(r)
    return run


def decide(window, start_ts, unlock_epochs, need_seconds, history=(), other_unlocks=()):
    """window newest first. Returns None (no ruling) or (kind, reason, seconds)."""
    w = [r for r in window if r["ts"] >= start_ts]  # only time the produce was actually booked in
    if not w:
        return None
    seconds = w[0]["ts"] - w[-1]["ts"]
    if seconds < need_seconds:
        return None
    if any(not r["mains_ok"] for r in w):
        return "operator", "Mains power was cut during the breach", seconds

    first = w[-1]
    # a door closed shortly before the breach still explains the heat
    before = [r for r in history if r["linked"] and r["epoch"] == first["epoch"]
              and 0 < first["ts"] - r["ts"] <= settings.door_grace_seconds]
    door_times = [r["ts"] for r in [*w, *before] if r["door_open"]]
    if not door_times:
        return "operator", "Temperature rose above the SLA with door closed and power on: cooling failure", seconds

    since = min(door_times) - UNLOCK_GRACE_S
    if any(since <= t <= w[0]["ts"] for t in unlock_epochs):
        return "user", "Door was left open after the farmer's OTP unlock", seconds
    if any(since <= t <= w[0]["ts"] for t in other_unlocks):
        return None  # another farmer's door: bystanders get neither blame nor refund
    return "operator", "Door was open with no farmer unlock: access control failed", seconds


def refund_paise(booking, breach_start_ts):
    """Pro-rata share of the booking left unused from the start of the breach."""
    total = max(1, booking["end_ts"] - booking["start_ts"])
    remaining = max(0, booking["end_ts"] - max(booking["start_ts"], breach_start_ts))
    if not remaining:
        return 0
    return min(booking["amount_paise"], max(100, round(booking["amount_paise"] * remaining / total)))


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
    limit = max(200, need // 3 * 2 + 100)
    limit = max(limit, 2000)  # keeps earlier door readings in view during long breaches  # readings arrive every ~3 s
    with db.pool.connection() as conn:
        sla = float(conn.execute("select sla_max_c from chambers where id=%s",
                                 (chamber_id,)).fetchone()["sla_max_c"])
        readings = conn.execute(
            "select epoch, seq, ts, temp, door_open, mains_ok, linked from telemetry "
            "where chamber_id=%s order by epoch desc, seq desc limit %s",
            (chamber_id, limit)).fetchall()
        window = breach_window(readings, sla)
        bookings = conn.execute(
            "select id, crates, hours, rate_paise, amount_paise, "
            "extract(epoch from starts_at)::bigint as start_ts, "
            "extract(epoch from ends_at)::bigint as end_ts from bookings "
            "where chamber_id=%s and status='active' and (verdict is null or verdict='user') "
            "and starts_at <= now() and ends_at >= now()", (chamber_id,)).fetchall() if window else []

    seconds = window[0]["ts"] - window[-1]["ts"] if window else 0
    breach = {"chamber_id": chamber_id, "active": bool(window), "seconds": seconds,
              "needed": need, "sla": sla}
    live.chamber(chamber_id)["breach"] = breach
    live.publish("breach", breach)

    for b in bookings:
        with db.pool.connection() as conn:
            rows = conn.execute(
                "select booking_id, extract(epoch from acked_at)::bigint as t from unlock_events "
                "where chamber_id=%s and acked_at is not null", (chamber_id,)).fetchall()
        own = [r["t"] for r in rows if r["booking_id"] == b["id"]]
        others = [r["t"] for r in rows if r["booking_id"] != b["id"]]
        ruling = decide(window, b["start_ts"], own, need, readings, others)
        if ruling:
            breach_start = [r["ts"] for r in window if r["ts"] >= b["start_ts"]][-1]
            rule(chamber_id, b, window[0]["seq"], breach_start, *ruling)


def rule(chamber_id, booking, seq, breach_start, kind, reason, seconds):
    # one farmer warning per booking; an operator verdict may replace it, and is then final
    open_to = "verdict is null" if kind == "user" else "(verdict is null or verdict='user')"
    with db.pool.connection() as conn:
        claimed = conn.execute(f"update bookings set verdict=%s where id=%s and {open_to} "
                               "returning id", (kind, booking["id"])).fetchone()
        if not claimed:
            return
        conn.execute("insert into fault_events (booking_id, chamber_id, kind, reason, telemetry_seq) "
                     "values (%s,%s,%s,%s,%s)", (booking["id"], chamber_id, kind, reason, seq))
        refund = refund_paise(booking, breach_start) if kind == "operator" else 0
        if refund:
            conn.execute("insert into refunds (booking_id, amount_paise, status) values (%s,%s,'pending') "
                         "on conflict (booking_id) do nothing", (booking["id"], refund))
    log.info("verdict %s for booking %s: %s", kind, booking["id"], reason)
    live.publish("verdict", {"booking_id": booking["id"], "chamber_id": chamber_id, "kind": kind,
                             "reason": reason, "seconds": seconds, "refund_paise": refund,
                             "telemetry_seq": seq})
    if refund:
        issue_refund(booking["id"])


def razorpay_refund(payment_id, amount, booking_id):
    if (not payment_id or payment_id.startswith("pay_mock_") or not settings.razorpay_key_id
            or (settings.razorpay_mock_mode and not payment_id.startswith("pay_"))):
        return f"rfnd_mock_{secrets.token_hex(7)}"
    res = httpx.post(
        f"https://api.razorpay.com/v1/payments/{payment_id}/refund",
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        headers={"X-Refund-Idempotency": f"frostpay-refund-{booking_id}"},
        json={"amount": amount, "speed": "normal", "receipt": str(booking_id),
              "notes": {"reason": "FrostPay automatic refund: operator fault"}},
        timeout=15)
    res.raise_for_status()
    return res.json()["id"]


def issue_refund(booking_id):
    with db.pool.connection() as conn:
        # only a 'pending' or 'failed' refund can be taken, so two threads never both call Razorpay
        row = conn.execute("update refunds set status='processing', attempts=attempts+1, updated_at=now() "
                           "where booking_id=%s and (status in ('pending','failed') or (status='processing' "
                           "and updated_at < now() - interval '2 minutes')) returning amount_paise",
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
        conn.execute("update refunds set status=%s, razorpay_refund_id=%s, updated_at=now() "
                     "where booking_id=%s",
                     (status, refund_id, booking_id))
    live.publish("refund", {"booking_id": booking_id, "status": status,
                            "amount_paise": row["amount_paise"], "refund_id": refund_id})
    return status


# ---------- automatic retries ----------

_stopping = threading.Event()


def sweep():
    # backoff after each attempt: 2s, 4s, 8s, 16s; also rescues rows left in processing
    with db.pool.connection() as conn:
        rows = conn.execute(
            "select booking_id from refunds where attempts < %s and ("
            "(status in ('pending','failed') and updated_at <= now() - power(2, attempts) * interval '1 second') "
            "or (status='processing' and updated_at < now() - interval '2 minutes'))",
            (settings.refund_max_retries,)).fetchall()
    for row in rows:
        issue_refund(row["booking_id"])


def _sweep_loop():
    while not _stopping.wait(1):
        try:
            sweep()
        except Exception:
            log.exception("refund sweep failed")


def start():
    _stopping.clear()
    threading.Thread(target=_sweep_loop, daemon=True).start()


def stop():
    _stopping.set()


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
