import hashlib
import hmac
import json
import logging
import time
import uuid

import paho.mqtt.client as mqtt

from . import db, judge, live
from .config import settings

log = logging.getLogger("uvicorn.error")

GENESIS = "0" * 64
device_status = {}


def compute_hash(chamber_id, r):
    # field order and formatting must match buildReading() in sketch.ino
    fields = [chamber_id, r["epoch"], r["seq"], r["ts"], r["temp"], r["humidity"],
              int(r["door_open"]), int(r["mains_ok"]), r["prev_hash"]]
    return hashlib.sha256("|".join(str(f) for f in fields).encode()).hexdigest()


def sign(digest):
    return hmac.new(settings.device_key.encode(), digest.encode(), hashlib.sha256).hexdigest()


def store_reading(chamber_id, r):
    if compute_hash(chamber_id, r) != r["hash"] or not hmac.compare_digest(sign(r["hash"]), r["sig"]):
        log.warning("rejected reading seq=%s: bad hash or signature", r["seq"])
        return

    with db.pool.connection() as conn:
        last = conn.execute(
            "select seq, hash from telemetry where chamber_id=%s and epoch=%s "
            "order by seq desc limit 1", (chamber_id, r["epoch"])).fetchone()
        next_seq, head = (last["seq"] + 1, last["hash"]) if last else (1, GENESIS)
        linked = r["seq"] == next_seq and r["prev_hash"] == head

        cur = conn.execute(
            "insert into telemetry (chamber_id, epoch, seq, ts, temp, humidity, door_open, "
            "mains_ok, prev_hash, hash, sig, linked) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "on conflict (chamber_id, epoch, seq) do nothing",
            (chamber_id, r["epoch"], r["seq"], r["ts"], r["temp"], r["humidity"],
             bool(r["door_open"]), bool(r["mains_ok"]), r["prev_hash"], r["hash"], r["sig"], linked))

    if cur.rowcount:
        log.info("seq=%s temp=%s door_open=%s mains_ok=%s linked=%s",
                 r["seq"], r["temp"], r["door_open"], r["mains_ok"], linked)
        reading = {"chamber_id": chamber_id, "epoch": r["epoch"], "seq": r["seq"], "ts": r["ts"],
                   "temp": float(r["temp"]), "humidity": float(r["humidity"]),
                   "door_open": bool(r["door_open"]), "mains_ok": bool(r["mains_ok"]),
                   "hash": r["hash"], "linked": linked}
        live.chamber(chamber_id)["latest"] = reading
        live.publish("telemetry", reading)
        judge.submit(chamber_id)


def send_unlock(chamber_id, cmd_id):
    ts = int(time.time())
    payload = json.dumps({"action": "UNLOCK", "cmd_id": cmd_id, "ts": ts,
                          "sig": sign(f"UNLOCK|{chamber_id}|{cmd_id}|{ts}")})
    info = client.publish(f"frostpay/{chamber_id}/command", payload, qos=1)
    try:
        info.wait_for_publish(timeout=5)
        return info.is_published()
    except (ValueError, RuntimeError):
        return False


def record_ack(chamber_id, ack):
    if ack.get("status") != "UNLOCKED":
        return
    with db.pool.connection() as conn:
        row = conn.execute("update unlock_events set acked_at=now() "
                           "where cmd_id=%s and chamber_id=%s and acked_at is null "
                           "returning booking_id", (ack.get("cmd_id"), chamber_id)).fetchone()
    log.info("unlock %s confirmed by %s", ack.get("cmd_id"), chamber_id)
    if row:
        live.publish("unlock", {"booking_id": row["booking_id"], "chamber_id": chamber_id,
                                "cmd_id": ack.get("cmd_id")})


def on_connect(client, userdata, flags, reason_code, properties):
    log.info("MQTT connect: %s", reason_code)
    client.subscribe([("frostpay/+/telemetry", 1), ("frostpay/+/status", 1),
                      ("frostpay/+/ack", 1)])


def on_message(client, userdata, msg):
    # an uncaught error here would kill the MQTT thread
    try:
        _, chamber_id, kind = msg.topic.split("/")
        if kind == "telemetry":
            store_reading(chamber_id, json.loads(msg.payload))
        elif kind == "status":
            device_status[chamber_id] = msg.payload.decode()
            live.chamber(chamber_id)["status"] = device_status[chamber_id]
            live.publish("status", {"chamber_id": chamber_id, "status": device_status[chamber_id]})
        else:
            record_ack(chamber_id, json.loads(msg.payload))
    except Exception:
        log.exception("failed to handle %s", msg.topic)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                     client_id=f"fp-api-{uuid.uuid4().hex[:8]}")


def start():
    client.username_pw_set(settings.mqtt_user, settings.mqtt_pass)
    client.tls_set()
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(settings.mqtt_host, 8883)
    client.loop_start()


def stop():
    client.disconnect()
    client.loop_stop()
