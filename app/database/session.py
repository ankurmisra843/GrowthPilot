from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base


def create_database_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine and prepare a SQLite file directory."""

    url = make_url(database_url)
    options: dict[str, object] = {}

    if url.get_backend_name() == "sqlite":
        options["connect_args"] = {"check_same_thread": False}
        if url.database == ":memory:":
            options["poolclass"] = StaticPool
        elif url.database:
            Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)

    return create_engine(database_url, **options)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a session factory bound to an engine."""

    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )


def init_database(engine: Engine) -> None:
    """Create database tables that are absent."""

    from app.database import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Yield a database session with automatic cleanup."""

    with session_factory() as session:
        yield session
