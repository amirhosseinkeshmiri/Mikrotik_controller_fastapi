from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.database import database
from app.database.database import Base
from app.models.usage import UsageSample
from app.models.user import User


def test_user_and_usage_sample_models_persist_required_fields() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)

    with Session(engine) as db:
        user = User(
            display_name="Alice",
            mikrotik_username="alice",
            traffic_limit_bytes=1000,
            device_limit=2,
            active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            UsageSample(
                user_id=user.id,
                bytes_in=10,
                bytes_out=20,
                total_bytes=30,
                sampled_at=now,
            )
        )
        db.commit()

        stored = db.scalar(select(User).where(User.mikrotik_username == "alice"))
        sample = db.scalar(select(UsageSample))

    assert stored is not None and stored.display_name == "Alice"
    assert stored.created_at is not None and stored.updated_at is not None
    assert sample is not None and sample.total_bytes == 30


def test_initialize_database_adds_sync_and_usage_columns_to_existing_users_table(
    tmp_path, monkeypatch
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, display_name VARCHAR(255) NOT NULL, "
                "mikrotik_username VARCHAR(255) NOT NULL UNIQUE, "
                "traffic_limit_bytes BIGINT NOT NULL DEFAULT 0, "
                "device_limit INTEGER NOT NULL DEFAULT 1, "
                "active BOOLEAN NOT NULL DEFAULT 1, "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
    monkeypatch.setattr(database, "engine", engine)

    database.initialize_database()

    columns = {column["name"] for column in inspect(engine).get_columns("users")}
    assert {
        "sync_status",
        "sync_error",
        "usage_offset_in",
        "usage_offset_out",
        "last_router_bytes_in",
        "last_router_bytes_out",
    } <= columns
    with engine.connect() as connection:
        versions = connection.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).scalars().all()
    assert versions == [1, 2, 3]


def test_initialize_database_is_repeatable_and_safe_under_concurrent_startup(
    tmp_path, monkeypatch
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrent.db'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    monkeypatch.setattr(database, "engine", engine)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _index: database.initialize_database(), range(8)))
    database.initialize_database()

    assert results == [None] * 8
    with engine.connect() as connection:
        versions = connection.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).scalars().all()
    assert versions == [1, 2, 3]
