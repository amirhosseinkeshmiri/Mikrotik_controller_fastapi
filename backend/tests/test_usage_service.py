import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.database import Base
from app.models.usage import DailyUsageBaseline, UsageSample
from app.models.user import User
from app.services.usage import UsageService


class FakeRouter:
    async def list_users(self) -> list[dict]:
        return [{"name": "alice", "bytes-in": 40, "bytes-out": 2}]


@pytest.mark.asyncio
async def test_snapshot_and_range_query_persist_router_counter_history() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(display_name="Alice", mikrotik_username="alice"))
        db.commit()
        service = UsageService()

        count = await service.snapshot(db, FakeRouter())
        samples = service.history(db, "alice", "today", now=datetime.now(UTC))

    assert count == 1
    assert len(samples) == 1
    assert samples[0].bytes_in == 40
    assert samples[0].bytes_out == 2
    assert samples[0].total_bytes == 42


def test_today_usage_uses_exact_persisted_utc_midnight_baseline() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    midnight = datetime(2026, 9, 20, tzinfo=UTC)
    with Session(engine) as db:
        user = User(
            display_name="Alice",
            mikrotik_username="alice",
            created_at=midnight.replace(day=19),
        )
        db.add(user)
        db.flush()
        db.add(
            DailyUsageBaseline(
                user_id=user.id,
                utc_day=midnight.date(),
                total_bytes=100,
                captured_at=midnight,
                complete=True,
            )
        )
        db.commit()

        amount, complete = UsageService().today_usage(
            db, user, 135, now=midnight.replace(hour=8)
        )

    assert amount == 35
    assert complete is True


def test_today_usage_is_complete_for_user_created_today() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    midnight = datetime(2026, 9, 20, tzinfo=UTC)
    with Session(engine) as db:
        user = User(
            display_name="Alice",
            mikrotik_username="alice",
            created_at=midnight.replace(hour=3),
        )
        db.add(user)
        db.commit()

        amount, complete = UsageService().today_usage(db, user, 35, now=midnight.replace(hour=8))

    assert amount == 35
    assert complete is True


def test_today_usage_without_midnight_baseline_is_explicitly_degraded() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    midnight = datetime(2026, 9, 20, tzinfo=UTC)
    with Session(engine) as db:
        user = User(
            display_name="Alice",
            mikrotik_username="alice",
            created_at=midnight.replace(day=19),
        )
        db.add(user)
        db.flush()
        db.add(
            UsageSample(
                user_id=user.id,
                bytes_in=110,
                bytes_out=0,
                total_bytes=110,
                sampled_at=midnight.replace(hour=2),
            )
        )
        db.commit()

        amount, complete = UsageService().today_usage(db, user, 135, now=midnight.replace(hour=8))

    assert amount == 25
    assert complete is False


@pytest.mark.asyncio
async def test_midnight_baseline_and_reset_during_day_keep_utc_delta_accurate() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    midnight = datetime(2026, 9, 20, tzinfo=UTC)
    with Session(engine) as db:
        user = User(
            display_name="Alice",
            mikrotik_username="alice",
            created_at=midnight.replace(day=19),
            usage_offset_in=100,
        )
        db.add(user)
        db.commit()
        router = FakeRouter()
        await UsageService().capture_daily_baselines(db, router, now=midnight)
        user.usage_offset_in = 140

        amount, complete = UsageService().today_usage(db, user, 155, now=midnight.replace(hour=8))

    assert amount == 13
    assert complete is True


@pytest.mark.asyncio
async def test_snapshot_collection_key_is_singleton_across_workers(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'usage.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(display_name="Alice", mikrotik_username="alice"))
        db.commit()

    class SlowRouter(FakeRouter):
        async def list_users(self) -> list[dict]:
            await asyncio.sleep(0.02)
            return await super().list_users()

    async def collect() -> int:
        with Session(engine) as db:
            return await UsageService().snapshot(
                db, SlowRouter(), collection_key="2026-09-20T00:00Z"
            )

    counts = await asyncio.gather(collect(), collect())
    with Session(engine) as db:
        samples = list(db.scalars(select(UsageSample)))

    assert sorted(counts) == [0, 1]
    assert len(samples) == 1
