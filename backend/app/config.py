from functools import lru_cache
from typing import Literal

from argon2 import extract_parameters
from argon2.exceptions import InvalidHashError
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    environment: Literal["development", "test", "production"] = "development"
    session_secret: str = Field(default="", repr=False)
    session_cookie_name: str = "hotspot_session"
    session_ttl_seconds: int = Field(default=3600, ge=300, le=86400)
    admin_username: str = "admin"
    admin_password_hash: str = Field(default="", repr=False)
    login_rate_limit: int = Field(default=5, ge=1)
    sensitive_rate_limit: int = Field(default=60, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024)
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver", "test"]
    cors_origins: list[str] = ["http://localhost:3000"]
    docs_enabled: bool = True

    mikrotik_host: str = "192.168.88.1"
    mikrotik_username: str = "web-api"
    mikrotik_password: str = Field(default="CHANGE_ME", repr=False)
    mikrotik_port: int = Field(default=443, ge=1, le=65535)
    mikrotik_use_ssl: bool = True
    mikrotik_verify_ssl: bool = True

    database_url: str = "sqlite:///./database.db"
    frontend_url: str = "http://localhost:3000"
    usage_snapshot_enabled: bool = True
    usage_snapshot_interval_seconds: int = Field(default=300, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment != "production":
            return self
        placeholders = {"", "change_me", "changeme", "password", "secret"}
        errors: list[str] = []
        if self.mikrotik_password.strip().lower() in placeholders:
            errors.append("MIKROTIK_PASSWORD must not be a placeholder")
        if not self.mikrotik_use_ssl:
            errors.append("MIKROTIK_USE_SSL must be true")
        if not self.mikrotik_verify_ssl:
            errors.append("MIKROTIK_VERIFY_SSL must be true")
        if len(self.session_secret.encode()) < 32 or self.session_secret.lower() in placeholders:
            errors.append("SESSION_SECRET must contain at least 32 bytes")
        if not self.admin_password_hash.startswith("$argon2"):
            errors.append("ADMIN_PASSWORD_HASH must be an Argon2 hash")
        else:
            try:
                parameters = extract_parameters(self.admin_password_hash)
                if parameters.memory_cost < 65_536 or parameters.time_cost < 3:
                    errors.append("ADMIN_PASSWORD_HASH uses weak Argon2 parameters")
            except InvalidHashError:
                errors.append("ADMIN_PASSWORD_HASH must be a valid Argon2 hash")
        if errors:
            raise ValueError("; ".join(errors))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

