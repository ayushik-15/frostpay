import hashlib
import hmac
import json
import secrets
import uuid

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import db, mqtt_worker
from .config import settings

router = APIRouter()

CHAMBER_ID = "CH-04"
RATE_PAISE = 200
MAX_ATTEMPTS = 5


class BookingIn(BaseModel):
    farmer_name: str = Field("Ramesh", min_length=1, max_length=60)
    crates: int = Field(5, ge=1, le=100)
    hours: int = Field(24, ge=1, le=720)


class PaymentIn(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class UnlockIn(BaseModel):
    otp: str = Field(pattern=r"^\d{6}$")


def mock_mode():
    return settings.razorpay_mock_mode or not settings.razorpay_key_id


def hmac_hex(key, message: bytes):
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def otp_hash(booking_id, code):
    # keyed hash: a plain SHA-256 of six digits can be guessed from the database
    return hmac_hex(settings.otp_secret, f"{booking_id}|{code}".encode())


def get_booking(conn, booking_id, lock=False):
    booking = conn.execute(
        "select id, chamber_id, farmer_name, crates, hours, amount_paise, status, "
        "razorpay_order_id, starts_at, ends_at, ends_at < now() as ended "
        "from bookings where id=%s" + (" for update" if lock else ""), (booking_id,)).fetchone()
    if not booking:
        raise HTTPException(404, "Booking not found")
    return booking


def create_order(booking_id, amount):
    if mock_mode():
        return f"order_mock_{secrets.token_hex(8)}"
    res = httpx.post(
        "https://api.razorpay.com/v1/orders",
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        json={"amount": amount, "currency": "INR", "receipt": str(booking_id)},
        timeout=15,
    )
    if res.is_error:
        raise HTTPException(502, "Razorpay order creation failed")
    return res.json()["id"]


def activate(conn, order_id, payment_id, source):
    # safe to call twice: checkout and webhook both report the same payment
    booking = conn.execute(
        "update bookings set status='active', razorpay_payment_id=%s, starts_at=now(), "
        "ends_at=now() + make_interval(hours => hours) "
        "where razorpay_order_id=%s and status='created' returning id, amount_paise",
        (payment_id, order_id)).fetchone()
    if booking:
        conn.execute(
            "insert into payments (booking_id, order_id, payment_id, amount_paise, source) "
            "values (%s,%s,%s,%s,%s) on conflict (payment_id) do nothing",
            (booking["id"], order_id, payment_id, booking["amount_paise"], source))


def confirm_and_issue_otp(booking_id, order_id, payment_id, source):
    code = f"{secrets.randbelow(10**6):06d}"
    with db.pool.connection() as conn:
        get_booking(conn, booking_id, lock=True)
        activate(conn, order_id, payment_id, source)
        if get_booking(conn, booking_id)["status"] != "active":
            raise HTTPException(409, "Booking is not active")
        if conn.execute("select 1 from unlock_events where booking_id=%s and acked_at is not null",
                        (booking_id,)).fetchone():
            raise HTTPException(409, "Door already unlocked for this payment")
        # failed_attempts is deliberately kept, so a new code cannot clear a lockout
        conn.execute(
            "insert into access_codes (booking_id, code_hash, expires_at) "
            "values (%s,%s, now() + interval '10 minutes') on conflict (booking_id) do update "
            "set code_hash=excluded.code_hash, expires_at=excluded.expires_at, used_at=null",
            (booking_id, otp_hash(booking_id, code)))
    return {"status": "active", "otp": code, "otp_valid_minutes": 10}


@router.post("/api/bookings", status_code=201)
def create_booking(data: BookingIn):
    booking_id = uuid.uuid4()
    amount = data.crates * data.hours * RATE_PAISE
    order_id = create_order(booking_id, amount)
    with db.pool.connection() as conn:
        conn.execute(
            "insert into bookings (id, chamber_id, farmer_name, crates, hours, amount_paise, "
            "razorpay_order_id) values (%s,%s,%s,%s,%s,%s,%s)",
            (booking_id, CHAMBER_ID, data.farmer_name, data.crates, data.hours, amount, order_id))
    return {"booking_id": booking_id, "order_id": order_id, "amount_paise": amount,
            "key_id": settings.razorpay_key_id, "mock": mock_mode()}


@router.get("/api/bookings/{booking_id}")
def read_booking(booking_id: uuid.UUID):
    with db.pool.connection() as conn:
        booking = get_booking(conn, booking_id)
        booking["unlocks"] = conn.execute(
            "select cmd_id, requested_at, acked_at from unlock_events "
            "where booking_id=%s order by id", (booking_id,)).fetchall()
    return booking


@router.post("/api/bookings/{booking_id}/verify-payment")
def verify_payment(booking_id: uuid.UUID, data: PaymentIn):
    if mock_mode():
        raise HTTPException(400, "Mock mode is on, use mock-pay")
    with db.pool.connection() as conn:
        booking = get_booking(conn, booking_id)
    message = f"{data.razorpay_order_id}|{data.razorpay_payment_id}".encode()
    expected = hmac_hex(settings.razorpay_key_secret, message)
    if (data.razorpay_order_id != booking["razorpay_order_id"]
            or not hmac.compare_digest(expected, data.razorpay_signature)):
        raise HTTPException(400, "Invalid payment signature")
    return confirm_and_issue_otp(booking_id, data.razorpay_order_id,
                                 data.razorpay_payment_id, "checkout")


@router.post("/api/bookings/{booking_id}/mock-pay")
def mock_pay(booking_id: uuid.UUID):
    if not mock_mode():
        raise HTTPException(404, "Not found")
    with db.pool.connection() as conn:
        order_id = get_booking(conn, booking_id)["razorpay_order_id"]
    return confirm_and_issue_otp(booking_id, order_id, f"pay_mock_{booking_id.hex}", "mock")


@router.post("/api/bookings/{booking_id}/unlock")
def unlock(booking_id: uuid.UUID, data: UnlockIn):
    if (not mqtt_worker.client.is_connected()
            or mqtt_worker.device_status.get(CHAMBER_ID) == "offline"):
        raise HTTPException(503, "Chamber is offline, try again")

    # errors are raised after the block, otherwise the rollback would undo the attempt count
    error = None
    cmd_id = uuid.uuid4().hex
    with db.pool.connection() as conn:
        booking = get_booking(conn, booking_id, lock=True)
        code = conn.execute("select *, expires_at < now() as expired from access_codes "
                            "where booking_id=%s", (booking_id,)).fetchone()
        if booking["status"] != "active" or booking["ended"]:
            error = (409, "Booking is not active")
        elif not code or code["used_at"]:
            error = (409, "No unused code for this booking")
        elif code["failed_attempts"] >= MAX_ATTEMPTS:
            error = (423, "Locked after too many wrong codes")
        elif code["expired"]:
            error = (410, "Code expired")
        elif not hmac.compare_digest(code["code_hash"], otp_hash(booking_id, data.otp)):
            conn.execute("update access_codes set failed_attempts=failed_attempts+1 "
                         "where booking_id=%s", (booking_id,))
            error = (401, "Wrong code")
        else:
            conn.execute("update access_codes set used_at=now() where booking_id=%s", (booking_id,))
            conn.execute("insert into unlock_events (booking_id, chamber_id, cmd_id) "
                         "values (%s,%s,%s)", (booking_id, CHAMBER_ID, cmd_id))
    if error:
        raise HTTPException(*error)

    # the row is committed before publishing, so a fast ACK always finds it
    if not mqtt_worker.send_unlock(CHAMBER_ID, cmd_id):
        with db.pool.connection() as conn:
            conn.execute("update access_codes set used_at=null where booking_id=%s", (booking_id,))
        raise HTTPException(503, "Could not reach the broker")
    return {"status": "sent", "cmd_id": cmd_id}


def handle_event(event_id, event):
    with db.pool.connection() as conn:
        new = conn.execute(
            "insert into webhook_events (event_id, event_type) values (%s,%s) "
            "on conflict do nothing", (event_id, event["event"])).rowcount
        if new and event["event"] in ("payment.captured", "order.paid"):
            payment = event["payload"]["payment"]["entity"]
            activate(conn, payment["order_id"], payment["id"], "webhook")


@router.post("/api/webhooks/razorpay")
async def razorpay_webhook(request: Request):
    body = await request.body()
    secret = settings.razorpay_webhook_secret
    signature = request.headers.get("x-razorpay-signature", "")
    if not secret or not hmac.compare_digest(hmac_hex(secret, body), signature):
        raise HTTPException(400, "Invalid signature")
    event_id = request.headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest()
    await run_in_threadpool(handle_event, event_id, json.loads(body))
    return {"ok": True}


@router.get("/dev/checkout/{booking_id}", response_class=HTMLResponse, include_in_schema=False)
def checkout_page(booking_id: uuid.UUID):
    if mock_mode():
        raise HTTPException(404, "Not found")
    with db.pool.connection() as conn:
        booking = get_booking(conn, booking_id)
    options = json.dumps({"key": settings.razorpay_key_id, "name": "FrostPay",
                          "order_id": booking["razorpay_order_id"]})
    return f"""<body><script src="https://checkout.razorpay.com/v1/checkout.js"></script><script>
const options = {options};
options.handler = async (payment) => {{
  const res = await fetch("/api/bookings/{booking_id}/verify-payment", {{
    method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(payment)
  }});
  document.body.textContent = await res.text();
}};
new Razorpay(options).open();
</script></body>"""
