from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
connect_args = (
    {"check_same_thread": False, "timeout": 30}
    if settings.database_url.startswith("sqlite")
    else {}
)
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _column_names(connection: Connection, table: str) -> set[str]:
    rows = connection.exec_driver_sql(f'PRAGMA table_info("{table}")')
    return {str(row[1]) for row in rows}


def _migration_1_users(connection: Connection) -> None:
    existing = _column_names(connection, "users")
    additions = {
        "sync_status": "VARCHAR(32) NOT NULL DEFAULT 'in_sync'",
        "sync_error": "VARCHAR(1024)",
        "usage_offset_in": "BIGINT NOT NULL DEFAULT 0",
        "usage_offset_out": "BIGINT NOT NULL DEFAULT 0",
        "last_router_bytes_in": "BIGINT NOT NULL DEFAULT 0",
        "last_router_bytes_out": "BIGINT NOT NULL DEFAULT 0",
    }
    for name, definition in additions.items():
        if name not in existing:
            connection.exec_driver_sql(
                f'ALTER TABLE users ADD COLUMN "{name}" {definition}'
            )


def _migration_2_reset_audit(connection: Connection) -> None:
    if "usage_reset_id" not in _column_names(connection, "usage_samples"):
        connection.exec_driver_sql(
            "ALTER TABLE usage_samples ADD COLUMN usage_reset_id INTEGER "
            "REFERENCES usage_resets(id) ON DELETE SET NULL"
        )
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_usage_samples_reset "
        "ON usage_samples(usage_reset_id) WHERE usage_reset_id IS NOT NULL"
    )


def _migration_3_collection_lease(connection: Connection) -> None:
    if "collection_id" not in _column_names(connection, "usage_samples"):
        connection.exec_driver_sql(
            "ALTER TABLE usage_samples ADD COLUMN collection_id INTEGER "
            "REFERENCES usage_collections(id) ON DELETE SET NULL"
        )
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_usage_samples_collection "
        "ON usage_samples(user_id, collection_id) WHERE collection_id IS NOT NULL"
    )


_SQLITE_MIGRATIONS = (
    (1, _migration_1_users),
    (2, _migration_2_reset_audit),
    (3, _migration_3_collection_lease),
)


def initialize_database() -> None:
    """Create tables and apply serialized, versioned schema upgrades."""

    import app.models  # noqa: F401

    if engine.dialect.name != "sqlite":
        with engine.begin() as connection:
            Base.metadata.create_all(bind=connection)
        return

    with engine.connect() as connection:
        # SQLite's schema checks and ALTER statements must share one exclusive
        # transaction; otherwise two app workers can both observe a missing column.
        connection.exec_driver_sql("BEGIN EXCLUSIVE")
        try:
            Base.metadata.create_all(bind=connection)
            connection.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    "version INTEGER PRIMARY KEY, applied_at DATETIME NOT NULL "
                    "DEFAULT CURRENT_TIMESTAMP)"
                )
            )
            applied = set(
                connection.execute(text("SELECT version FROM schema_migrations"))
                .scalars()
                .all()
            )
            for version, migration in _SQLITE_MIGRATIONS:
                if version in applied:
                    continue
                migration(connection)
                connection.execute(
                    text("INSERT INTO schema_migrations(version) VALUES (:version)"),
                    {"version": version},
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
