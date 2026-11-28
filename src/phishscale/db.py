from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from phishscale.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _sqlite_pragmas(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        url = get_settings().database_url
        if url.startswith("sqlite"):
            _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
            event.listen(_engine, "connect", _sqlite_pragmas)
        else:
            _engine = create_engine(url, pool_pre_ping=True)
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


def reset_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


ADDED_COLUMNS: list[tuple[str, str, str]] = [
    ("organizations", "scope_domains", "JSON DEFAULT '[]'"),
    ("organizations", "scope_expires_at", "TIMESTAMP WITH TIME ZONE"),
    ("organizations", "scope_note", "TEXT"),
    ("runs", "created_by", "VARCHAR(100)"),
    ("runs", "created_by_name", "VARCHAR(200)"),
    ("runs", "approval_required", "BOOLEAN DEFAULT FALSE"),
    ("runs", "approved_by", "VARCHAR(100)"),
    ("runs", "approved_by_name", "VARCHAR(200)"),
    ("runs", "approved_at", "TIMESTAMP WITH TIME ZONE"),
    ("runs", "budget_usd", "FLOAT"),
    ("runs", "budget_items", "INTEGER"),
    ("runs", "spent_usd", "FLOAT DEFAULT 0"),
    ("runs", "stop_reason", "TEXT"),
    ("runs", "retest_of", "VARCHAR(32)"),
    ("run_items", "payload_sha256", "VARCHAR(64)"),
    ("run_items", "sent_at", "TIMESTAMP WITH TIME ZONE"),
    ("detectors", "meta", "JSON DEFAULT '{}'"),
]


def _add_missing_columns(engine: Engine) -> list[str]:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    added: list[str] = []
    with engine.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            if column not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                added.append(f"{table}.{column}")
    return added


def init_db() -> list[str]:
    from phishscale import models

    engine = get_engine()
    added = _add_missing_columns(engine)
    models.Base.metadata.create_all(engine)
    return added


def get_session() -> Iterator[Session]:
    session = session_factory()()
    try:
        yield session
    finally:
        session.close()
