"""Application configuration loaded from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()

DEFAULT_JWT_SECRET = "dev-only-secret-change-me-in-production"


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the IFM System."""

    app_name: str
    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str
    jwt_expire_minutes: int
    password_hash_iterations: int
    reminder_lookahead_days: int
    sla_hours: dict[str, int]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings read from environment variables."""
    return Settings(
        app_name=os.getenv(
            "APP_NAME", "Infrastructure and Facilities Management System"
        ),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./ifm.db"),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY", DEFAULT_JWT_SECRET),
        jwt_algorithm="HS256",
        jwt_expire_minutes=int(os.getenv("JWT_EXPIRE_MINUTES", "60")),
        password_hash_iterations=int(os.getenv("PASSWORD_HASH_ITERATIONS", "390000")),
        reminder_lookahead_days=int(os.getenv("REMINDER_LOOKAHEAD_DAYS", "3")),
        sla_hours={
            "low": int(os.getenv("SLA_HOURS_LOW", "72")),
            "medium": int(os.getenv("SLA_HOURS_MEDIUM", "48")),
            "high": int(os.getenv("SLA_HOURS_HIGH", "24")),
            "critical": int(os.getenv("SLA_HOURS_CRITICAL", "4")),
        },
    )
