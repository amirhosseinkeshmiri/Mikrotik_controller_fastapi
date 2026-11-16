from collections.abc import Generator
from threading import Lock
from time import monotonic, sleep
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
_sqlite_wal_lock = Lock()


def _configure_sqlite_connection(
    dbapi_connection: Any, _connection_record: Any
) -> None:
    """Apply connection-local SQLite integrity settings."""

    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def _create_engine(database_url: str) -> Engine:
    connect_args = (
        {"check_same_thread": False, "timeout": 30}
        if database_url.startswith("sqlite")
        else {}
    )
    application_engine = create_engine(database_url, connect_args=connect_args)
    if application_engine.dialect.name == "sqlite":
        event.listen(application_engine, "connect", _configure_sqlite_connection)
    return application_engine


engine = _create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _enable_sqlite_wal(connection: Connection, timeout_seconds: float = 30) -> None:
    """Enable WAL with bounded retries during concurrent process startup."""

    deadline = monotonic() + timeout_seconds
    with _sqlite_wal_lock:
        while True:
            current_mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
            if str(current_mode).lower() == "wal":
                return
            try:
                journal_mode = connection.exec_driver_sql(
                    "PRAGMA journal_mode=WAL"
                ).scalar()
            except OperationalError as exc:
                connection.rollback()
                if "locked" not in str(exc).lower() or monotonic() >= deadline:
                    raise
                sleep(0.1)
                continue
            if str(journal_mode).lower() != "wal":
                raise RuntimeError(
                    f"SQLite WAL mode is unavailable (journal_mode={journal_mode!r})"
                )
            return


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
    """Create or upgrade a development SQLite database.

    Production databases are managed explicitly with Alembic before the API
    process starts. Keeping PostgreSQL DDL out of application startup prevents
    concurrent workers from racing schema changes.
    """

    import app.models  # noqa: F401

    if engine.dialect.name != "sqlite":
        return

    with engine.connect() as connection:
        # WAL is persistent for file databases and permits readers while the single
        # application worker writes. In-memory SQLite has no durable WAL mode.
        if engine.url.database not in (None, "", ":memory:"):
            _enable_sqlite_wal(connection)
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
