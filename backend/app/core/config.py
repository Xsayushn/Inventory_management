"""Application configuration loaded from environment variables and .env files."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing_extensions import Self

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime settings for API, database, JWT auth, and QR token signing."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Indus QR Inventory & Delivery System"
    environment: str = "development"

    database_url: str = (
        "postgresql+psycopg://inventory_user:inventory_pass@127.0.0.1:5432/inventory_db"
    )
    test_database_url: str = (
        "postgresql+psycopg://inventory_user:inventory_pass@127.0.0.1:5432/inventory_test_db"
    )

    jwt_secret_key: str = Field(
        default="indus-qr-inventory-dev-jwt-secret-key-2026-change-in-prod",
        min_length=16,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 720

    qr_signing_private_key_path: str = ".keys/qr_ec_private.pem"
    qr_signing_private_key_pem: SecretStr | None = None
    qr_token_ttl_days: int = 30

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_postgres_driver(cls, value: str) -> str:
        """Use the installed psycopg v3 driver for common hosted Postgres URLs."""
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @model_validator(mode="after")
    def validate_production_settings(self) -> Self:
        """Reject development credentials when the application runs in production."""
        if self.environment.strip().lower() == "production":
            if len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must contain at least 32 characters in production."
                )
            if self.jwt_secret_key in {
                "indus-qr-inventory-dev-jwt-secret-key-2026-change-in-prod",
                "dev-change-this-jwt-secret-key-min-32-chars-long-987654",
            } or self.jwt_secret_key.startswith("replace_with_"):
                raise ValueError("JWT_SECRET_KEY must be replaced with a unique production secret.")
            if self.database_url == (
                "postgresql+psycopg://inventory_user:inventory_pass@127.0.0.1:5432/inventory_db"
            ):
                raise ValueError("DATABASE_URL must be explicitly configured in production.")
            has_private_key_secret = bool(
                self.qr_signing_private_key_pem
                and self.qr_signing_private_key_pem.get_secret_value().strip()
            )
            if not has_private_key_secret and not Path(
                self.qr_signing_private_key_path
            ).is_absolute():
                raise ValueError(
                    "Production requires QR_SIGNING_PRIVATE_KEY_PEM or an absolute persistent "
                    "QR_SIGNING_PRIVATE_KEY_PATH."
                )
        return self

    @property
    def resolved_qr_private_key_path(self) -> Path:
        """Resolve the EC private key path relative to backend root if not absolute."""
        raw = Path(self.qr_signing_private_key_path)
        if raw.is_absolute():
            return raw
        return BACKEND_DIR / raw

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
