from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.usage import DailyUsageBaseline, UsageCollection, UsageSample
from app.models.user import User

BYTES_PER_GB = 1024**3
UsageRange = Literal["today", "7d", "30d"]


def gb_to_bytes(gigabytes: float) -> int:
    return int(gigabytes * BYTES_PER_GB)


def bytes_to_gb(byte_count: int) -> float:
    return byte_count / BYTES_PER_GB


class UsageService:
    """Collects and queries persisted usage snapshots."""

    @staticmethod
    def raw_counters(router_user: dict[str, Any]) -> tuple[int, int]:
        return (
            int(router_user.get("bytes-in", 0) or 0),
            int(router_user.get("bytes-out", 0) or 0),
        )

    @staticmethod
    def lifetime_counters(
        user: User, router_user: dict[str, Any], *, detect_reset: bool = False
    ) -> tuple[int, int]:
        raw_in, raw_out = UsageService.raw_counters(router_user)
        if detect_reset:
            if raw_in < user.last_router_bytes_in:
                user.usage_offset_in += user.last_router_bytes_in
            if raw_out < user.last_router_bytes_out:
                user.usage_offset_out += user.last_router_bytes_out
            user.last_router_bytes_in = raw_in
            user.last_router_bytes_out = raw_out
        return user.usage_offset_in + raw_in, user.usage_offset_out + raw_out

    def add_sample(
        self,
        db: Session,
        user: User,
        router_user: dict[str, Any],
        *,
        collection_id: int | None = None,
    ) -> UsageSample:
        bytes_in, bytes_out = self.lifetime_counters(
            user, router_user, detect_reset=True
        )
        sample = UsageSample(
            user_id=user.id,
            bytes_in=bytes_in,
            bytes_out=bytes_out,
            total_bytes=bytes_in + bytes_out,
            collection_id=collection_id,
        )
        db.add(sample)
        return sample

    async def snapshot(
        self,
        db: Session,
        mikrotik: Any,
        *,
        collection_key: str | None = None,
    ) -> int:
        collection: UsageCollection | None = None
        if collection_key is not None:
            now = datetime.now(UTC)
            owner = uuid4().hex
            collection = db.scalar(
                select(UsageCollection).where(
                    UsageCollection.collection_key == collection_key
                )
            )
            if collection is None:
                collection = UsageCollection(
                    collection_key=collection_key,
                    status="pending",
                    lease_owner=owner,
                    lease_expires_at=now + timedelta(minutes=5),
                )
                db.add(collection)
                try:
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    collection = db.scalar(
                        select(UsageCollection).where(
                            UsageCollection.collection_key == collection_key
                        )
                    )
                    if collection is None:
                        raise
                else:
                    db.refresh(collection)
            if collection.lease_owner != owner:
                lease_expires = collection.lease_expires_at
                if lease_expires.tzinfo is None:
                    lease_expires = lease_expires.replace(tzinfo=UTC)
                if collection.status == "completed" or lease_expires > now:
                    return 0
                claimed = db.execute(
                    update(UsageCollection)
                    .where(
                        UsageCollection.id == collection.id,
                        UsageCollection.status != "completed",
                        UsageCollection.lease_expires_at <= now,
                    )
                    .values(
                        lease_owner=owner,
                        lease_expires_at=now + timedelta(minutes=5),
                    )
                )
                db.commit()
                if claimed.rowcount != 1:
                    return 0
                db.refresh(collection)
        router_users = {
            str(item.get("name")): item for item in await mikrotik.list_users()
        }
        users = list(db.scalars(select(User)))
        count = 0
        for user in users:
            router_user = router_users.get(user.mikrotik_username)
            if router_user is None:
                user.sync_status = "error"
                user.sync_error = "local user is missing from router"
                continue
            if user.sync_error == "local user is missing from router":
                user.sync_status = "in_sync"
                user.sync_error = None
            self.add_sample(
                db,
                user,
                router_user,
                collection_id=collection.id if collection is not None else None,
            )
            count += 1
        if collection is not None:
            collection.status = "completed"
            collection.completed_at = datetime.now(UTC)
        db.commit()
        return count

    async def capture_daily_baselines(
        self, db: Session, mikrotik: Any, *, now: datetime | None = None
    ) -> int:
        captured_at = now or datetime.now(UTC)
        if captured_at.tzinfo is None:
            captured_at = captured_at.replace(tzinfo=UTC)
        captured_at = captured_at.astimezone(UTC)
        day_start = captured_at.replace(hour=0, minute=0, second=0, microsecond=0)
        router_users = {
            str(item.get("name")): item for item in await mikrotik.list_users()
        }
        count = 0
        for user in db.scalars(select(User)):
            router_user = router_users.get(user.mikrotik_username)
            if router_user is None:
                continue
            lifetime = sum(self.lifetime_counters(user, router_user, detect_reset=True))
            baseline = db.scalar(
                select(DailyUsageBaseline).where(
                    DailyUsageBaseline.user_id == user.id,
                    DailyUsageBaseline.utc_day == captured_at.date(),
                )
            )
            if baseline is None:
                db.add(
                    DailyUsageBaseline(
                        user_id=user.id,
                        utc_day=captured_at.date(),
                        total_bytes=lifetime,
                        captured_at=captured_at,
                        complete=captured_at == day_start,
                    )
                )
                count += 1
        db.commit()
        return count

    def history(
        self,
        db: Session,
        username: str,
        range_name: UsageRange,
        *,
        now: datetime | None = None,
    ) -> list[UsageSample]:
        current = now or datetime.now(UTC)
        if range_name == "today":
            start = current.replace(hour=0, minute=0, second=0, microsecond=0)
        elif range_name == "7d":
            start = current - timedelta(days=7)
        elif range_name == "30d":
            start = current - timedelta(days=30)
        else:
            raise ValueError("range must be today, 7d, or 30d")
        query = (
            select(UsageSample)
            .join(User)
            .where(
                User.mikrotik_username == username,
                UsageSample.sampled_at >= start,
            )
            .order_by(UsageSample.sampled_at)
        )
        return list(db.scalars(query))

    def today_usage(
        self,
        db: Session,
        user: User,
        current_total: int,
        *,
        now: datetime | None = None,
    ) -> tuple[int, bool]:
        current = now or datetime.now(UTC)
        day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
        baseline = db.scalar(
            select(DailyUsageBaseline)
            .where(
                DailyUsageBaseline.user_id == user.id,
                DailyUsageBaseline.utc_day == day_start.date(),
            )
            .limit(1)
        )
        if baseline is not None:
            return max(current_total - baseline.total_bytes, 0), baseline.complete
        created_at = user.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        if created_at >= day_start:
            return current_total, True
        previous = db.scalar(
            select(UsageSample)
            .where(
                UsageSample.user_id == user.id,
                UsageSample.sampled_at <= day_start,
            )
            .order_by(UsageSample.sampled_at.desc())
            .limit(1)
        )
        if previous is not None:
            return max(current_total - previous.total_bytes, 0), False
        first_today = db.scalar(
            select(UsageSample)
            .where(
                UsageSample.user_id == user.id,
                UsageSample.sampled_at >= day_start,
            )
            .order_by(UsageSample.sampled_at)
            .limit(1)
        )
        return (
            max(current_total - (first_today.total_bytes if first_today else 0), 0),
            False,
        )
