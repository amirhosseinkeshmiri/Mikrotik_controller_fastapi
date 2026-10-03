from fastapi import FastAPI

from app.config import Settings
from app.main import build_usage_scheduler


def test_usage_scheduler_is_configurable_and_can_be_disabled() -> None:
    scheduler = build_usage_scheduler(
        FastAPI(),
        Settings(usage_snapshot_enabled=False, mikrotik_password="secret"),
    )

    assert scheduler is None


def test_usage_scheduler_has_utc_midnight_baseline_job() -> None:
    scheduler = build_usage_scheduler(
        FastAPI(), Settings(usage_snapshot_enabled=True, mikrotik_password="secret")
    )

    assert scheduler is not None
    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert "daily-usage-baseline" in jobs
    assert "hour='0'" in str(jobs["daily-usage-baseline"].trigger)
    assert "minute='0'" in str(jobs["daily-usage-baseline"].trigger)
    assert str(jobs["daily-usage-baseline"].trigger.timezone) == "UTC"
