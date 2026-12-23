import hashlib
import threading
import time
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

import init_db
from app import judge, mqtt_worker
from app.config import settings
from app.main import app

CH = "CH-04"
NOW = int(time.time())


# ---------- pure logic ----------

def r(ts, temp=12.0, door=0, mains=1):
    return {"seq": ts // 3, "epoch": 1, "linked": True, "ts": ts, "temp": temp, "door_open": door, "mains_ok": mains}


def newest_first(rows):
    return list(reversed(rows))


def test_breach_window_stops_at_first_normal_reading():
    rows = newest_first([r(0, 4), r(3, 12), r(6, 12), r(9, 12)])
    assert [x["ts"] for x in judge.breach_window(rows, 8.0)] == [9, 6, 3]
    assert judge.breach_window(newest_first([r(0, 12), r(3, 4)]), 8.0) == []


def test_decide_needs_sustained_breach():
    w = newest_first([r(0), r(10), r(19)])
    assert judge.decide(w, 0, [], 20) is None
    assert judge.decide(newest_first([r(0), r(20)]), 0, [], 20)[0] == "operator"


def test_decide_power_cut_beats_open_door():
    w = newest_first([r(0, mains=0, door=1), r(30)])
    assert judge.decide(w, 0, [5], 20)[:2] == ("operator", "Mains power was cut during the breach")


def test_decide_user_fault_only_if_farmer_unlocked_recently():
    w = newest_first([r(1000, door=1), r(1030, door=1)])
    assert judge.decide(w, 0, [990], 20)[0] == "user"
    assert judge.decide(w, 0, [1000 - 901], 20)[0] == "operator"  # unlock too long before
    assert judge.decide(w, 0, [], 20)[0] == "operator"


def test_decide_ignores_time_before_booking_started():
    w = newest_first([r(0), r(100), r(110)])
    assert judge.decide(w, 100, [], 20) is None  # only 10 s of the breach was inside the booking


def test_refund_is_pro_rata_on_remaining_time():
    b = {"amount_paise": 24000, "start_ts": 0, "end_ts": 86400}
    assert judge.refund_paise(b, 21600) == 18000
    assert judge.refund_paise(b, -5) == 24000
    assert judge.refund_paise(b, 86399) == 100
    assert judge.refund_paise(b, 86400) == 0


# ---------- end to end against Postgres ----------

class Chain:
    def __init__(self, n):
        self.epoch, self.seq, self.prev = NOW + n, 1, "0" * 64

    def feed(self, ts, temp, door=0, mains=1):
        rd = {"epoch": self.epoch, "seq": self.seq, "ts": ts, "temp": f"{temp:.1f}",
              "humidity": "70.0", "door_open": door, "mains_ok": mains, "prev_hash": self.prev}
        rd["hash"] = mqtt_worker.compute_hash(CH, rd)
        rd["sig"] = mqtt_worker.sign(rd["hash"])
        mqtt_worker.store_reading(CH, rd)
        self.prev, self.seq = rd["hash"], self.seq + 1


def breach(chain, start, seconds, **kw):
    for t in range(0, seconds + 3, 3):
        chain.feed(start + t, 12.0, **kw)


def recover(chain, ts):
    """End the outage so the next scenario starts from a healthy chamber (test clocks run ahead of real time)."""
    for i in range(2):
        chain.feed(ts + i * 3, 4.0)
    time.sleep(0.6)


def wait_for(fn, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.1)
    return None


def wipe():
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("truncate refunds, fault_events, unlock_events, access_codes, payments, "
                     "webhook_events, telemetry, bookings cascade")


@pytest.fixture(scope="module")
def client():
    init_db.main()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("truncate refunds, fault_events, unlock_events, access_codes, payments, "
                     "webhook_events, telemetry, bookings cascade")
    with TestClient(app) as c:
        yield c


def new_booking(client, crates=5, hours=24):
    b = client.post("/api/bookings", json={"farmer_name": "Ramesh", "crates": crates, "hours": hours}).json()
    assert client.post(f"/api/bookings/{b['booking_id']}/mock-pay").status_code == 200
    return b["booking_id"]


def verdict(client, booking_id):
    return wait_for(lambda: client.get(f"/api/bookings/{booking_id}/outcome").json()["verdict"])


def ack_unlock(booking_id):
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into unlock_events (booking_id, chamber_id, cmd_id, acked_at) "
                     "values (%s,%s,%s,now())", (booking_id, CH, uuid.uuid4().hex))


def test_power_cut_refunds_the_farmer_exactly_once(client):
    bid = new_booking(client)
    c = Chain(1)
    for i in range(4):
        c.feed(NOW + i * 3, 4.0)
    breach(c, NOW + 12, 24, mains=0)
    assert verdict(client, bid) == "operator"
    out = wait_for(lambda: (o := client.get(f"/api/bookings/{bid}/outcome").json())["refund"]
                   and o["refund"]["status"] == "processed" and o)
    assert out["refund"]["amount_paise"] >= 23900  # nearly the whole booking was unused
    assert out["refund"]["razorpay_refund_id"].startswith("rfnd_mock_")
    assert "Mains" in out["fault"]["reason"]
    for i in range(3):
        c.feed(NOW + 60 + i * 3, 12.0, mains=0)
    time.sleep(1)
    recover(c, NOW + 80)
    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute("select count(*) from refunds where booking_id=%s", (bid,)).fetchone()[0] == 1
        assert conn.execute("select count(*) from fault_events where booking_id=%s", (bid,)).fetchone()[0] == 1


def test_door_left_open_after_farmer_unlock_is_user_fault_no_refund(client):
    bid = new_booking(client)
    ack_unlock(bid)
    c = Chain(2)
    breach(c, NOW + 100, 24, door=1)
    assert verdict(client, bid) == "user"
    out = client.get(f"/api/bookings/{bid}/outcome").json()
    assert out["refund"] is None and "left open" in out["fault"]["reason"]
    recover(c, NOW + 150)


def test_door_open_without_a_farmer_unlock_is_operator_fault(client):
    with psycopg.connect(settings.database_url) as conn:  # else an earlier unlock makes this a bystander
        conn.execute("delete from unlock_events")
    bid = new_booking(client)
    c = Chain(3)
    breach(c, NOW + 200, 24, door=1)
    assert verdict(client, bid) == "operator"
    assert "no farmer unlock" in client.get(f"/api/bookings/{bid}/outcome").json()["fault"]["reason"]
    recover(c, NOW + 250)


def test_short_spike_gets_no_verdict(client):
    bid = new_booking(client)
    c = Chain(4)
    breach(c, NOW + 300, 6)
    for i in range(3):
        c.feed(NOW + 312 + i * 3, 4.0)
    time.sleep(1.5)
    assert client.get(f"/api/bookings/{bid}/outcome").json()["verdict"] is None


def test_refund_race_calls_razorpay_once(client, monkeypatch):
    bid = new_booking(client)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("update bookings set verdict='operator' where id=%s", (bid,))
        conn.execute("insert into refunds (booking_id, amount_paise, status) values (%s,1000,'pending')", (bid,))
    calls = []
    monkeypatch.setattr(judge, "razorpay_refund", lambda *a: (time.sleep(0.3), calls.append(a), "rfnd_x")[2])
    threads = [threading.Thread(target=judge.issue_refund, args=(uuid.UUID(bid),)) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == 1


def test_failed_refund_can_be_retried(client, monkeypatch):
    bid = new_booking(client)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into refunds (booking_id, amount_paise, status) values (%s,1000,'pending')", (bid,))

    def boom(*a):
        raise RuntimeError("razorpay down")
    monkeypatch.setattr(judge, "razorpay_refund", boom)
    assert judge.issue_refund(uuid.UUID(bid)) == "failed"
    monkeypatch.undo()
    assert client.post(f"/api/refunds/{bid}/retry").json()["status"] == "processed"


def test_chain_endpoint_lets_a_browser_rebuild_every_hash(client):
    data = client.get(f"/api/chambers/{CH}/chain?limit=50&epoch={NOW + 1}").json()
    rows = data["readings"]
    assert len(rows) > 10
    for prev, row in zip(rows, rows[1:]):
        pre = "|".join(str(x) for x in [CH, row["epoch"], row["seq"], row["ts"], row["temp"],
                                        row["humidity"], row["door_open"], row["mains_ok"], row["prev_hash"]])
        assert hashlib.sha256(pre.encode()).hexdigest() == row["hash"]
        assert row["prev_hash"] == prev["hash"] and row["seq"] == prev["seq"] + 1


def test_live_feed_snapshot_then_telemetry(client):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "snapshot"
        c = Chain(9)
        c.feed(NOW + 900, 5.5)
        seen = {}
        for _ in range(6):
            msg = ws.receive_json()
            seen[msg["type"]] = msg["data"]
            if "telemetry" in seen:
                break
        assert seen["telemetry"]["temp"] == 5.5 and seen["telemetry"]["door_open"] is False


def test_lists_for_the_dashboards(client):
    assert len(client.get(f"/api/chambers/{CH}/bookings").json()) >= 4
    kinds = {e["kind"] for e in client.get(f"/api/chambers/{CH}/events").json()}
    assert kinds == {"operator", "user"}


# ---------- hardening ----------

def settle(client, booking_id):
    time.sleep(0.5)
    judge.evaluate(CH)
    out = client.get(f"/api/bookings/{booking_id}/outcome").json()
    return out["verdict"], out["refund"]


def start(client, n=1):
    wipe()
    ids = [new_booking(client) for _ in range(n)]
    return ids, int(time.time()) + 2


def test_restart_does_not_join_epochs(client):
    (bid,), t = start(client)
    Chain(1).feed(t, 12.0)
    time.sleep(0.3)
    Chain(2).feed(t + 40, 12.0)
    assert settle(client, bid) == (None, None)


def test_unlinked_readings_are_ignored(client):
    (bid,), t = start(client)
    c = Chain(3)
    for i in range(10):
        c.prev = "f" * 64
        c.feed(t + i * 3, 12.0)
    assert settle(client, bid) == (None, None)


def test_bystander_is_not_refunded_for_another_farmers_door(client):
    (a, b), t = start(client, 2)
    ack_unlock(a)
    breach(Chain(4), t, 24, door=1)
    assert settle(client, a) == ("user", None)
    assert settle(client, b) == (None, None)


def test_heat_just_after_door_closes_is_user_then_power_cut_upgrades(client):
    (bid,), t = start(client)
    ack_unlock(bid)
    c = Chain(5)
    c.feed(t, 4.0, door=1)
    breach(c, t + 3, 24)
    assert settle(client, bid) == ("user", None)
    time.sleep(0.3)
    breach(c, t + 30, 24, mains=0)
    verdict_, refund = settle(client, bid)
    assert verdict_ == "operator" and refund["amount_paise"] >= 23900


def test_mains_cut_alone_refunds(client):
    (bid,), t = start(client)
    c = Chain(6)
    for i in range(9):
        c.feed(t + i * 3, 4.0, mains=0)
    assert settle(client, bid)[0] == "operator"


def test_live_refund_sends_idempotency_key_and_retries(client, monkeypatch):
    (bid,), _ = start(client)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("update bookings set razorpay_payment_id='pay_Real123' where id=%s", (bid,))
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_x")
    seen = []

    def post(url, **kw):
        seen.append(kw["headers"]["X-Refund-Idempotency"])
        if len(seen) < 3:
            raise RuntimeError("timeout")
        return type("Res", (), {"raise_for_status": lambda s: None, "json": lambda s: {"id": "rfnd_live"}})()

    monkeypatch.setattr(judge.httpx, "post", post)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into refunds (booking_id, amount_paise, status) values (%s,1000,'pending')", (bid,))
    query = "select status, attempts from refunds where booking_id=%s"

    def done():
        with psycopg.connect(settings.database_url) as conn:
            return conn.execute(query, (bid,)).fetchone() == ("processed", 3)

    assert wait_for(done, timeout=20)
    assert seen == [f"frostpay-refund-{bid}"] * 3
