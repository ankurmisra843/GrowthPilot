from sqlalchemy import select

from app.database.models import ResearchRecord
from app.database.session import (
    create_database_engine,
    create_session_factory,
    init_database,
)


def test_database_initializes_and_persists_record() -> None:
    engine = create_database_engine("sqlite:///:memory:")
    init_database(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        session.add(
            ResearchRecord(
                canonical_domain="example.com",
                name="Example Store",
            )
        )
        session.commit()

    with session_factory() as session:
        record = session.scalar(
            select(ResearchRecord).where(
                ResearchRecord.canonical_domain == "example.com"
            )
        )

    assert record is not None
    assert record.name == "Example Store"
