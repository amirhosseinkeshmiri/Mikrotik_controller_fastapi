from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.database import Base

if TYPE_CHECKING:
    from app.models.usage import UsageSample


def utc_now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mikrotik_username: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    traffic_limit_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    device_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sync_status: Mapped[str] = mapped_column(
        String(32), default="in_sync", nullable=False
    )
    sync_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    usage_offset_in: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    usage_offset_out: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    last_router_bytes_in: Mapped[int] = mapped_column(
        BigInteger, default=0, nullable=False
    )
    last_router_bytes_out: Mapped[int] = mapped_column(
        BigInteger, default=0, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    usage_samples: Mapped[list["UsageSample"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

