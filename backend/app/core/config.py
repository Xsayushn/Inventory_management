"""Application configuration loaded from environment variables and .env files."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    qr_token_ttl_days: int = 30

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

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
