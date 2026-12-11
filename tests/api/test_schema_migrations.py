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
def migrated_postgres(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Engine, str]]:
    url = make_url(get_settings().database_url).update_query_dict({"connect_timeout": "3"})
    admin = create_engine(url)
    try:
        with admin.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        admin.dispose()
        if os.getenv("CI"):
            raise
        pytest.skip("PostgreSQL is required for migration integration tests")

    schema = f"hackforge_test_{uuid4().hex}"
    quoted = admin.dialect.identifier_preparer.quote(schema)
    with admin.begin() as connection:
        connection.exec_driver_sql(f"CREATE SCHEMA {quoted}")
    monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema},public")
    engine = create_engine(url)
    database_url = str(url)
    alembic(database_url, "upgrade", "head")
    yield engine, database_url
    engine.dispose()
    with admin.begin() as connection:
        connection.exec_driver_sql(f"DROP SCHEMA IF EXISTS {quoted} CASCADE")
    admin.dispose()


def alembic(database_url: str, action: str, *args: str) -> None:
    config = Config("apps/api/alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    getattr(command, action)(config, *args)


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


def event(source_id: int, **fields: object) -> dict[str, object]:
    return {
        "source_id": source_id,
        "external_id": uuid4().hex,
        "title": "Example",
        "url": "https://example.test/event",
        **fields,
    }


def source_id(engine: Engine) -> int:
    with Session(engine) as session:
        seed_sources(session)
    with engine.connect() as connection:
        value = connection.scalar(text("SELECT id FROM sources WHERE name = 'Devpost'"))
    assert value is not None
    return int(value)


def test_alembic_check_reports_no_model_drift(migrated_postgres: tuple[Engine, str]) -> None:
    _, database_url = migrated_postgres
    alembic(database_url, "check")


def test_migration_downgrade_removes_enums_and_upgrade_succeeds(
    migrated_postgres: tuple[Engine, str],
) -> None:
    engine, database_url = migrated_postgres
    alembic(database_url, "downgrade", "base")
    with engine.connect() as connection:
        for name in ("hackathon_mode", "prize_kind"):
            assert connection.scalar(text("SELECT to_regtype(:name)"), {"name": name}) is None
    alembic(database_url, "upgrade", "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('sources')")) == "sources"


@pytest.mark.parametrize(
    ("table", "values"),
    [
        pytest.param(
            "sources",
            {"name": "Bad", "base_url": "https://bad.test", "scraper_status": "unknown"},
            id="ck_sources_scraper_status_values",
        ),
        pytest.param("scraper_runs", {"status": "unknown"}, id="ck_scraper_runs_status_values"),
        pytest.param(
            "scraper_runs", {"items_found": -1}, id="ck_scraper_runs_items_found_nonnegative"
        ),
        pytest.param("scraper_runs", {"items_new": -1}, id="ck_scraper_runs_items_new_nonnegative"),
        pytest.param("hackathons", {"team_min": 0}, id="ck_hackathons_team_min_gte_1"),
        pytest.param(
            "hackathons", {"team_min": 2, "team_max": 1}, id="ck_hackathons_team_max_gte_min"
        ),
        pytest.param(
            "hackathons",
            {
                "start_at": datetime(2026, 2, 2, tzinfo=UTC),
                "end_at": datetime(2026, 2, 1, tzinfo=UTC),
            },
            id="ck_hackathons_end_at_gte_start_at",
        ),
        pytest.param(
            "hackathons",
            {"entry_fee_inr": Decimal("-0.01")},
            id="ck_hackathons_entry_fee_nonnegative",
        ),
        pytest.param(
            "hackathons",
            {"participants_count": -1},
            id="ck_hackathons_participants_count_nonnegative",
        ),
        pytest.param(
            "hackathons",
            {"winning_teams_count": -1},
            id="ck_hackathons_winning_teams_count_nonnegative",
        ),
        pytest.param(
            "hackathon_prizes", {"amount_inr": -1}, id="ck_hackathon_prizes_amount_nonnegative"
        ),
    ],
)
def test_check_constraint_rejects_bad_row(
    migrated_postgres: tuple[Engine, str], table: str, values: dict[str, object]
) -> None:
    engine, _ = migrated_postgres
    seeded_source_id = source_id(engine)
    if table == "sources":
        reject_row(engine, table, values)
    elif table == "scraper_runs":
        reject_row(engine, table, {"source_id": seeded_source_id, **values})
    elif table == "hackathons":
        reject_row(engine, table, event(seeded_source_id, **values))
    else:
        hackathon_id = insert_row(engine, "hackathons", event(seeded_source_id))
        reject_row(
            engine,
            table,
            {"hackathon_id": hackathon_id, "label": "Invalid prize", "kind": "cash", **values},
        )


def test_seed_sources_is_idempotent_through_unique_constraint(
    migrated_postgres: tuple[Engine, str],
) -> None:
    engine, _ = migrated_postgres
    with Session(engine) as session:
        seed_sources(session)
        seed_sources(session)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM sources")) == 1


@pytest.mark.parametrize(
    ("name", "base_url"),
    [
        pytest.param("Other", "https://devpost.com", id="uq_sources_base_url"),
        pytest.param("Devpost", "https://other.test", id="uq_sources_name"),
    ],
)
def test_source_unique_constraints_reject_duplicates(
    migrated_postgres: tuple[Engine, str], name: str, base_url: str
) -> None:
    engine, _ = migrated_postgres
    source_id(engine)
    reject_row(engine, "sources", {"name": name, "base_url": base_url})


def test_hackathon_source_external_id_unique_constraint_rejects_duplicate(
    migrated_postgres: tuple[Engine, str],
) -> None:
    engine, _ = migrated_postgres
    seeded_source_id = source_id(engine)
    insert_row(engine, "hackathons", event(seeded_source_id, external_id="unique-event"))
    reject_row(engine, "hackathons", event(seeded_source_id, external_id="unique-event"))


def test_deleting_hackathon_cascades_to_prizes(migrated_postgres: tuple[Engine, str]) -> None:
    engine, _ = migrated_postgres
    hackathon_id = insert_row(engine, "hackathons", event(source_id(engine)))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO hackathon_prizes (hackathon_id, label, kind) "
                "VALUES (:id, 'Prize', 'cash')"
            ),
            {"id": hackathon_id},
        )
        connection.execute(text("DELETE FROM hackathons WHERE id = :id"), {"id": hackathon_id})
        assert (
            connection.scalar(
                text("SELECT count(*) FROM hackathon_prizes WHERE hackathon_id = :id"),
                {"id": hackathon_id},
            )
            == 0
        )
