from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

import app.models  # noqa: F401
from alembic import command
from app.database.database import Base


def test_initial_alembic_migration_creates_expected_schema(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "alembic.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path}")
    backend_root = Path(__file__).parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "alembic"))

    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{database_path}")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "daily_usage_baselines",
        "rate_limit_events",
        "usage_collections",
        "usage_resets",
        "usage_samples",
        "users",
    }
    assert {index["name"] for index in inspector.get_indexes("users")} == {
        "ix_users_mikrotik_username"
    }
    foreign_keys = inspector.get_foreign_keys("usage_samples")
    assert {(fk["referred_table"], fk["options"].get("ondelete")) for fk in foreign_keys} == {
        ("usage_collections", "SET NULL"),
        ("usage_resets", "SET NULL"),
        ("users", "CASCADE"),
    }
    with engine.connect() as connection:
        migration_context = MigrationContext.configure(connection)
        assert compare_metadata(migration_context, Base.metadata) == []
    engine.dispose()
