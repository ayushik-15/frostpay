<div align="center">

# ❄️ FrostPay

**IoT Cold-Storage Escrow & SLA Audit: the sensor log decides who pays.**

![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32-Wokwi_simulated-E7352C?logo=espressif&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)
![Vercel](https://img.shields.io/badge/Frontend-Vercel-000000?logo=vercel&logoColor=white)
![Render](https://img.shields.io/badge/Backend-Render-46E3B7?logo=render&logoColor=black)

[**Live App**](https://frostpay-black.vercel.app) · [**API Docs**](https://frostpay-backend.onrender.com/docs) · [**Wokwi Hardware**](https://wokwi.com/projects/484144848232536065) · [**Source**](https://github.com/ayushik-15/frostpay)

</div>

> **Prototype scope:** the hardware is a **simulated ESP32 on Wokwi**, and payments are **Razorpay Test Mode or mock only**. No real money moves. The Render free-tier backend may take ~30–50 seconds to wake on first load.

---

## The Problem

When produce spoils in a shared rural cold room, the farmer may blame a power cut and the operator may blame an open door. Without trusted evidence, nobody can settle it.

A monitoring dashboard alone does not fix this. It can show that the temperature rose, but it does not tie that reading to a paid booking, assign fault or move money. FrostPay connects all three.

---

## How FrostPay Works

1. **Book.** A farmer books crate space in chamber `CH-04` at **₹2 per crate per hour**, with a cooling SLA of **8.0°C or below**.
2. **Pay upfront.** Payment goes through Razorpay Test Mode or mock mode. This is an escrow-style prototype: funds are captured and later refunded, not held in a licensed escrow account.
3. **Unlock.** The farmer receives a 6-digit, single-use OTP valid for 10 minutes. It triggers the relay, and the device returns an ACK.
4. **Monitor.** The ESP32 sends signed, hash-linked telemetry about every 3 seconds.
5. **Judge and settle.** A sustained breach is ruled on automatically. Operator faults refund the unused booking time, counted from the start of the breach.

### Fault Attribution Matrix

A *breach* means temperature above 8.0°C or mains power off, sustained for `BREACH_SECONDS`.

| Condition during breach | Verdict | Payout |
|---|---|---|
| Mains power cut | Operator fault | Automatic pro-rata refund |
| Above 8.0°C, door closed, mains on (cooling failure) | Operator fault | Automatic pro-rata refund |
| Door left open after the farmer's OTP unlock | Farmer fault | No refund |
| Door open with no farmer OTP unlock (access control failed) | Operator fault | Automatic pro-rata refund |

- Heat that starts within 60 seconds of a door being open is still treated as door-related.
- If another farmer opened the shared chamber, bystander bookings receive no verdict from that door event.
- A farmer warning can later become an operator verdict, for example after a power cut. An operator verdict is final, and each booking is refunded at most once.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Edge["Edge (simulated)"]
        E["Wokwi ESP32<br/>DHT22 · door · mains · relay + LED"]
    end
    M["EMQX Cloud<br/>MQTT over TLS :8883"]
    subgraph Cloud["FastAPI on Render"]
        W["MQTT worker<br/>verify hash + HMAC"]
        J["Judge Engine"]
        A["REST + WebSocket"]
    end
    DB[("Neon PostgreSQL")]
    R["Razorpay<br/>Test / Mock"]
    UI["React on Vercel<br/>Farmer · Operator · Verifier"]

    E -- "telemetry, status, ACK" --> M --> W
    A -- "signed UNLOCK" --> M --> E
    W --> DB
    W --> J
    J <--> DB
    J -- refunds --> R
    A <--> R
    A <--> DB
    UI <-->|"HTTPS + WSS /ws"| A
    W --> A
    J --> A
```

---

## Cryptographic Audit & Network Resilience

**Hash chain.** Each reading's SHA-256 digest covers these fields, in this order:

```text
chamber_id|epoch|seq|ts|temp|humidity|door_open|mains_ok|prev_hash
```

- `epoch` identifies one device boot, and `seq` orders readings within it.
- The first reading of an epoch uses 64 zeros as `prev_hash`.
- The device signs each digest with HMAC-SHA256. The server rejects a bad hash or signature.
- The judge ignores unlinked readings and never joins two epochs.

**Network drops.** The device keeps the one unconfirmed reading and resends it unchanged, so a retry does not fork the chain. It does **not** yet store the other readings from an outage.

**Browser verification.** The Hash Verifier recomputes SHA-256 with the Web Crypto API. **Simulate Tamper** edits a local copy to show the mismatch, and an **Evidence Certificate** can be printed. The browser does not check HMAC signatures, because the key stays secret.

---

## Live Visual Walkthrough

| 1. Safe state | 2. OTP unlock |
|:---:|:---:|
| ![Safe at 4°C](docs/01-safe-4c.png) | ![OTP unlock](docs/02-otp-unlock.png) |
| **Wokwi:** 4.0°C, door closed, mains on. **App:** green safe banner. | **Wokwi:** relay on, UNLOCKED LED lit. **App:** unlock confirmed by ACK. |
| **3. Breach and refund** | **4. Tamper detection** |
| ![Breach and refund](docs/03-breach-refund.png) | ![Hash tamper](docs/04-hash-tamper.png) |
| **Wokwi:** above 8.0°C or mains cut. **App:** operator fault and refund status. | **App:** editing reading `#51` cascades a SHA-256 mismatch (`EXPECTED` vs. `RECOMPUTED`) across every downstream row. |

---

## Key Features by Role

| Farmer | Operator & Audit | Hash Verifier |
|---|---|---|
| Live temperature and safety status | Live thermal chart with 8.0°C line | Epoch selection |
| Booking with rupee estimate | Sensor pills: temp, humidity, door, mains | Browser-side SHA-256 check |
| Pay, receive OTP, unlock | Bookings, verdicts and refunds | Simulate Tamper and reset |
| Refund status | Fault event feed | Printable Evidence Certificate |

All three views are available in **English and हिन्दी**, in a light, high-contrast theme.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Hardware (simulated) | ESP32 on Wokwi, DHT22, door and mains switches, relay + LED |
| Messaging | EMQX Cloud, MQTT over TLS |
| Backend | FastAPI, psycopg, Paho-MQTT, WebSockets |
| Database | PostgreSQL on Neon |
| Payments | Razorpay Test Mode (Orders, Checkout, Webhooks, Refunds) or mock |
| Frontend | React, Vite, Tailwind CSS v4 |
| Hosting | Render (backend), Vercel (frontend) |

## Repository Structure

```text
frostpay/
├── docs/                Walkthrough screenshots
├── firmware/            sketch.ino, diagram.json, libraries.txt, secrets.example.h
├── backend/
│   ├── app/             main.py, config.py, bookings.py, judge.py, live.py,
│   │                    mqtt_worker.py, db.py, schema.sql
│   ├── tests/           test_judge.py
│   ├── init_db.py
│   └── requirements.txt
└── frontend/
    └── src/             App.jsx, components/, lib/
```

---

## Local Setup

You need Python, Node.js, a Neon database, an EMQX Cloud deployment and a Wokwi account. Commands are for PowerShell.

### Backend

```powershell
git clone [https://github.com/ayushik-15/frostpay](https://github.com/ayushik-15/frostpay)
cd frostpay/backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # fill in the values below
python init_db.py
uvicorn app.main:app --reload
```

| Variable | Notes |
|---|---|
| `DATABASE_URL` | Required. Neon connection string |
| `MQTT_HOST`, `MQTT_USER`, `MQTT_PASS` | Required. Backend broker login |
| `DEVICE_KEY` | Required. Must match the firmware |
| `OTP_SECRET` | Required. Long random string |
| `FRONTEND_ORIGIN` | The one allowed web origin, without a trailing slash. Default `http://localhost:5173` |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Test keys. An empty key ID means mock mode |
| `RAZORPAY_WEBHOOK_SECRET` | For webhooks |
| `RAZORPAY_MOCK_MODE` | `true` forces mock payments |
| `BREACH_SECONDS` | Default `1800`. Use `20` for demos |
| `DOOR_GRACE_SECONDS` | Default `60` |
| `REFUND_MAX_RETRIES` | Default `5` |

### Frontend

```powershell
cd frostpay/frontend
npm install
copy .env.example .env
npm run dev
```

Set `VITE_API_URL` to your backend, for example `http://localhost:8000`. It defaults to the Render API. The backend's `FRONTEND_ORIGIN` must match the frontend's address.

### Firmware

1. In a new Wokwi ESP32 project, add `sketch.ino`, `diagram.json` and `libraries.txt` from `firmware/`.
2. Create `secrets.h` from `secrets.example.h` with the broker host, device login, `DEVICE_KEY` and CA certificate.
3. Start the simulation.

Anyone with a shared Wokwi link can read its files. Never put credentials you care about in a public project.

### Tests

The tests **erase table data**, so use a throwaway local PostgreSQL database, never Neon.

```powershell
createdb -U postgres -E UTF8 frostpay_test
cd frostpay/backend
pip install pytest
$env:TEST_DATABASE_URL="postgresql://postgres@localhost/frostpay_test"
pytest
```

---

## Business Model & Roadmap

**Model (assumptions, not yet validated):** sell to FPOs, cooperatives and private cold-storage operators, with about ₹499 per chamber per month plus a 1.5% transaction fee. The estimated retrofit kit is about ₹1,500.

| Phase | Plans |
|---|---|
| 1. Field-ready | Physical ESP32 and probes, battery backup, offline buffering, LoRaWAN or NB-IoT, user authentication |
| 2. Scale | Crop-specific SLAs, UPI AutoPay or Razorpay Route, multi-chamber hubs |
| 3. Platform | Parametric crop-insurance and agri-credit APIs, with farmer consent |

---

## Known Limitations

- One unlock per payment: a second unlock for produce pickup is not supported yet.
- No user login. Booking lists are publicly readable.
- A single DHT22 cannot detect physical tampering with the sensor.
- The judge runs only when readings arrive, so it cannot rule during a total outage.

## Disclaimer, License & Team

FrostPay is a hackathon prototype, not a certified cold-chain, insurance or payment-escrow service. No open-source license has been added yet.

**Team Astro, Chandigarh University:** Ayushi Kushwaha (Team Lead) and Mahika Negi.