from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    mikrotik_host: str = "192.168.88.1"
    mikrotik_username: str = "web-api"
    mikrotik_password: str = Field(default="CHANGE_ME", repr=False)
    mikrotik_port: int = Field(default=443, ge=1, le=65535)
    mikrotik_use_ssl: bool = True
    mikrotik_verify_ssl: bool = False

    database_url: str = "sqlite:///./database.db"
    frontend_url: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

