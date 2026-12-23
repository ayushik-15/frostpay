import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# WARNING: the tests TRUNCATE every table. Never point them at your real Neon database.
# They need a throwaway Postgres: set TEST_DATABASE_URL, e.g. postgresql://postgres@localhost/frostpay_test
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost/frostpay_test")
os.environ.update(MQTT_HOST="localhost", MQTT_USER="t", MQTT_PASS="t", DEVICE_KEY="test-device-key",
                  OTP_SECRET="test-otp-secret", RAZORPAY_MOCK_MODE="true", BREACH_SECONDS="20")
