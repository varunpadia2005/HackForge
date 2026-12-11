import os
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from apps.api.app.config import get_settings
from apps.api.scripts.seed_sources import seed_sources


@pytest.fixture
def clean_postgres(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Engine, str]]:
    url = make_url(get_settings().database_url).update_query_dict({"connect_timeout": "3"})
    admin = create_engine(url.set(database="postgres"))
    try:
        with admin.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        admin.dispose()
        if os.getenv("CI"):
            raise
        pytest.skip("PostgreSQL is required for migration integration tests")
    database = f"hackforge_test_{uuid4().hex}"
    quoted = admin.dialect.identifier_preparer.quote(database)
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql(f"CREATE DATABASE {quoted}")
    test_url = url.set(database=database)
    engine = create_engine(test_url)
    monkeypatch.setenv("DATABASE_URL", str(test_url))
    yield engine, str(test_url)
    engine.dispose()
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)")
    admin.dispose()


def insert_row(engine: Engine, table: str, values: dict[str, object]) -> int:
    columns = ", ".join(values)
    binds = ", ".join(f":{column}" for column in values)
    with engine.begin() as connection:
        result = connection.execute(
            text(f"INSERT INTO {table} ({columns}) VALUES ({binds}) RETURNING id"), values
        )
        return int(result.scalar_one())


def reject_row(engine: Engine, table: str, values: dict[str, object]) -> None:
    with pytest.raises(IntegrityError):
        insert_row(engine, table, values)


def test_schema_migrations_and_constraints_on_clean_postgres(
    clean_postgres: tuple[Engine, str],
) -> None:
    engine, database_url = clean_postgres

    def alembic(*args: str) -> None:
        config = Config("apps/api/alembic.ini")
        config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
        getattr(command, args[0])(config, *args[1:])

    def event(**fields: object) -> dict[str, object]:
        return {
            "source_id": source_id,
            "external_id": uuid4().hex,
            "title": "Example",
            "url": "https://example.test/event",
            **fields,
        }

    alembic("upgrade", "head")
    for _ in range(2):
        with Session(engine) as session:
            seed_sources(session)
    with engine.connect() as connection:
        source_id = connection.scalar(text("SELECT id FROM sources WHERE name = 'Devpost'"))
        for name, expected in (
            ("hackathon_mode", ["online", "offline", "hybrid"]),
            ("prize_kind", ["cash", "credits", "voucher", "swag", "other"]),
        ):
            labels = connection.scalars(
                text(
                    "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                    "WHERE t.typname = :name ORDER BY e.enumsortorder"
                ),
                {"name": name},
            ).all()
            assert labels == expected
    assert source_id is not None

    invalid_rows = [
        ("sources", {"name": "Other", "base_url": "https://devpost.com"}),
        ("sources", {"name": "Devpost", "base_url": "https://other.test"}),
        ("sources", {"name": "Bad", "base_url": "https://bad.test", "scraper_status": "unknown"}),
        ("scraper_runs", {"source_id": source_id, "status": "unknown"}),
        ("scraper_runs", {"source_id": source_id, "items_found": -1}),
        ("scraper_runs", {"source_id": source_id, "items_new": -1}),
        ("hackathons", event(team_min=0)),
        ("hackathons", event(team_min=2, team_max=1)),
        (
            "hackathons",
            event(
                start_at=datetime(2026, 2, 2, tzinfo=UTC),
                end_at=datetime(2026, 2, 1, tzinfo=UTC),
            ),
        ),
        ("hackathons", event(entry_fee_inr=Decimal("-0.01"))),
        ("hackathons", event(participants_count=-1)),
        ("hackathons", event(winning_teams_count=-1)),
    ]
    for table, values in invalid_rows:
        reject_row(engine, table, values)

    hackathon_id = insert_row(engine, "hackathons", event(external_id="unique-event"))
    reject_row(engine, "hackathons", event(external_id="unique-event"))
    reject_row(
        engine,
        "hackathon_prizes",
        {"hackathon_id": hackathon_id, "label": "Bad prize", "kind": "cash", "amount_inr": -1},
    )
    cascade_id = insert_row(engine, "hackathons", event(external_id="cascade-event"))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO hackathon_prizes (hackathon_id, label, kind) "
                "VALUES (:id, 'Prize', 'cash')"
            ),
            {"id": cascade_id},
        )
        connection.execute(text("DELETE FROM hackathons WHERE id = :id"), {"id": cascade_id})
        assert (
            connection.scalar(
                text("SELECT count(*) FROM hackathon_prizes WHERE hackathon_id = :id"),
                {"id": cascade_id},
            )
            == 0
        )

    alembic("downgrade", "base")
    with engine.connect() as connection:
        for name in ("hackathon_mode", "prize_kind"):
            assert connection.scalar(text("SELECT to_regtype(:name)"), {"name": name}) is None
    alembic("upgrade", "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('sources')")) == "sources"
