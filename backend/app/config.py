from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    mqtt_host: str
    mqtt_user: str
    mqtt_pass: str
    device_key: str
    otp_secret: str
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_mock_mode: bool = False
    frontend_origin: str = "http://localhost:5173"
    breach_seconds: int = 1800  # sustained time above the SLA before the judge acts (set ~20 for demos)
    door_grace_seconds: int = 60
    refund_max_retries: int = 5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()