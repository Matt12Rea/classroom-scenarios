"""Database connection. SQLAlchemy lets the same code run on SQLite (dev) and
PostgreSQL/MySQL (production) by changing DATABASE_URL only."""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

_is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    pool_pre_ping=True,
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")     # enforce relationships
        cur.execute("PRAGMA journal_mode=WAL")    # readers don't block the writer
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one DB session per request. If the request fails for any
    reason, nothing half-finished is kept: the session is rolled back, then closed."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope():
    """A session for work outside a request (background tasks, start-up jobs):
    commits on success, rolls back on any error, always closes."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db():
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(engine)
    _add_missing_columns()


# Columns added after version 2.1.1. create_all() makes new tables but never changes an
# existing one, so a database from an earlier version gets them here. Each is nullable,
# so existing rows are left as they are.
_ADDED_COLUMNS = [("enrollments", "created_at", {"postgresql": "TIMESTAMP WITH TIME ZONE"}, "DATETIME")]


def _add_missing_columns():
    from sqlalchemy import inspect, text
    from sqlalchemy.exc import OperationalError, ProgrammingError
    insp = inspect(engine)
    for table, column, types, default_type in _ADDED_COLUMNS:
        if column in {c["name"] for c in insp.get_columns(table)}:
            continue
        col_type = types.get(engine.dialect.name, default_type)
        try:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
        except (OperationalError, ProgrammingError):
            # Several workers start at once; another one may have just added it.
            if column not in {c["name"] for c in inspect(engine).get_columns(table)}:
                raise
