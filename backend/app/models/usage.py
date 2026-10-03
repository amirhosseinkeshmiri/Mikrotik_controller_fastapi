from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.database import Base

if TYPE_CHECKING:
    from app.models.user import User


def utc_now() -> datetime:
    return datetime.now(UTC)


class UsageSample(Base):
    __tablename__ = "usage_samples"
    __table_args__ = (
        Index("ix_usage_samples_user_sampled", "user_id", "sampled_at"),
        UniqueConstraint("user_id", "collection_id", name="uq_usage_sample_collection"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bytes_in: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    bytes_out: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    usage_reset_id: Mapped[int | None] = mapped_column(
        ForeignKey("usage_resets.id", ondelete="SET NULL"), unique=True, nullable=True
    )
    collection_id: Mapped[int | None] = mapped_column(
        ForeignKey("usage_collections.id", ondelete="SET NULL"), nullable=True
    )
    sampled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    user: Mapped["User"] = relationship(back_populates="usage_samples")


class UsageReset(Base):
    __tablename__ = "usage_resets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    pre_reset_raw_in: Mapped[int] = mapped_column(BigInteger, nullable=False)
    pre_reset_raw_out: Mapped[int] = mapped_column(BigInteger, nullable=False)
    prior_offset_in: Mapped[int] = mapped_column(BigInteger, nullable=False)
    prior_offset_out: Mapped[int] = mapped_column(BigInteger, nullable=False)
    post_reset_raw_in: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    post_reset_raw_out: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    reset_attempted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DailyUsageBaseline(Base):
    __tablename__ = "daily_usage_baselines"
    __table_args__ = (
        UniqueConstraint("user_id", "utc_day", name="uq_daily_usage_user_day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    utc_day: Mapped[date] = mapped_column(Date, nullable=False)
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class UsageCollection(Base):
    __tablename__ = "usage_collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    lease_owner: Mapped[str] = mapped_column(String(64), nullable=False)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

