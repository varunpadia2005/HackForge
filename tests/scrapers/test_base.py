import os
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, func, make_url, select, text
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.config import get_settings
from apps.api.app.db.models import Hackathon, HackathonPrize, ScraperRun, Source
from apps.scrapers.base import (
    HackathonIn,
    PrizeIn,
    Scraper,
    _release_advisory_lock,
    run_scraper,
)


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    url = make_url(get_settings().database_url).update_query_dict({"connect_timeout": "3"})
    admin = create_engine(url)
    try:
        with admin.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        admin.dispose()
        if os.getenv("CI"):
            raise
        pytest.skip("PostgreSQL is required for scraper integration tests")

    schema = f"hackforge_scraper_test_{uuid4().hex}"
    quoted = admin.dialect.identifier_preparer.quote(schema)
    with admin.begin() as connection:
        connection.exec_driver_sql(f"CREATE SCHEMA {quoted}")
    monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema},public")
    from alembic import command
    from alembic.config import Config

    config = Config("apps/api/alembic.ini")
    config.set_main_option("sqlalchemy.url", str(url).replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_engine(url)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as session:
        session.add(Source(name="Devpost", base_url="https://devpost.com"))
    yield factory
    engine.dispose()
    with admin.begin() as connection:
        connection.exec_driver_sql(f"DROP SCHEMA IF EXISTS {quoted} CASCADE")
    admin.dispose()


class FakeScraper(Scraper[str, dict[str, object]]):
    def __init__(
        self,
        items: list[str] | None = None,
        *,
        failures: set[str] | None = None,
        invalid_items: set[str] | None = None,
        external_ids: dict[str, str] | None = None,
        prize_label: str = "Prize",
        prize_amount: Decimal = Decimal("100"),
        listing_error: Exception | None = None,
        entered: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self.items = items or []
        self.failures = failures or set()
        self.invalid_items = invalid_items or set()
        self.external_ids = external_ids or {}
        self.prize_label = prize_label
        self.prize_amount = prize_amount
        self.listing_error = listing_error
        self.entered = entered
        self.release = release

    def fetch_listing(self) -> list[str]:
        if self.entered is not None:
            self.entered.set()
            assert self.release is not None and self.release.wait(timeout=5)
        if self.listing_error is not None:
            raise self.listing_error
        return self.items

    def fetch_detail(self, item: str) -> dict[str, object]:
        if item in self.failures:
            raise RuntimeError(f"detail failed for {item}")
        url = "file:///invalid" if item in self.invalid_items else f"https://example.test/{item}"
        return {
            "external_id": self.external_ids.get(item, item),
            "title": f"Hackathon {item}",
            "url": url,
            "prizes": [
                {"label": self.prize_label, "amount_inr": self.prize_amount, "kind": "cash"}
            ],
        }

    def normalize(self, raw: dict[str, object]) -> HackathonIn:
        return HackathonIn.model_validate(raw)


def source_id(factory: sessionmaker[Session]) -> int:
    with factory() as session:
        return int(session.scalar(select(Source.id).where(Source.name == "Devpost")))


def run_status(factory: sessionmaker[Session], run_id: int) -> ScraperRun:
    with factory() as session:
        return session.get(ScraperRun, run_id)  # type: ignore[return-value]


def test_repeated_sync_upserts_one_hackathon_and_replaces_prizes(
    database: sessionmaker[Session],
) -> None:
    scraper = FakeScraper(["event-1"])
    first = run_scraper(scraper, source_id(database), database)
    scraper.prize_label = "Updated Prize"
    second = run_scraper(scraper, source_id(database), database)

    assert first is not None and second is not None
    assert run_status(database, first).items_new == 1
    assert run_status(database, second).items_new == 0
    with database() as session:
        assert session.scalar(select(func.count()).select_from(Hackathon)) == 1
        assert session.scalar(select(func.count()).select_from(HackathonPrize)) == 1
        assert session.scalar(select(HackathonPrize.label)) == "Updated Prize"


def test_duplicate_external_id_in_listing_counts_one_new_item(
    database: sessionmaker[Session],
) -> None:
    run_id = run_scraper(
        FakeScraper(["first", "second"], external_ids={"first": "same", "second": "same"}),
        source_id(database),
        database,
    )

    assert run_id is not None
    assert run_status(database, run_id).items_new == 1
    with database() as session:
        assert session.scalar(select(func.count()).select_from(Hackathon)) == 1


def test_failing_listing_records_failed_run_and_error(database: sessionmaker[Session]) -> None:
    with pytest.raises(RuntimeError, match="listing unavailable"):
        run_scraper(
            FakeScraper(listing_error=RuntimeError("listing unavailable")),
            source_id(database),
            database,
        )

    class DatabaseOverflowScraper(FakeScraper):
        def normalize(self, raw: dict[str, object]) -> HackathonIn:
            return HackathonIn.model_construct(
                external_id=str(raw["external_id"]),
                title=str(raw["title"]),
                url=str(raw["url"]),
                prizes=[
                    PrizeIn.model_construct(
                        label="Overflow",
                        amount_inr=Decimal("9999999999.999"),
                        kind="cash",
                    )
                ],
            )

    with pytest.raises(DataError, match="numeric field overflow"):
        run_scraper(DatabaseOverflowScraper(["numeric-overflow"]), source_id(database), database)
    with database() as session:
        runs = session.scalars(select(ScraperRun).order_by(ScraperRun.id)).all()
        assert len(runs) == 2
        assert [run.status for run in runs] == ["failed", "failed"]
        assert "listing unavailable" in (runs[0].error_text or "")
        assert "numeric field overflow" in (runs[1].error_text or "")
        assert session.scalar(select(func.count()).select_from(Hackathon)) == 0


def test_zero_item_listing_fails(database: sessionmaker[Session]) -> None:
    with pytest.raises(RuntimeError, match="minimum required is 1"):
        run_scraper(FakeScraper(), source_id(database), database)
    with database() as session:
        run = session.scalar(select(ScraperRun))
        assert run is not None and run.status == "failed"
        assert "returned 0 items" in (run.error_text or "")


def test_stale_running_row_is_closed_by_next_run(database: sessionmaker[Session]) -> None:
    source = source_id(database)
    with database.begin() as session:
        stale = ScraperRun(source_id=source)
        session.add(stale)
        session.flush()
        stale_id = stale.id

    next_id = run_scraper(FakeScraper(["event"]), source, database)

    assert next_id is not None
    stale_run = run_status(database, stale_id)
    assert stale_run.status == "failed"
    assert stale_run.error_text == "interrupted"
    assert stale_run.finished_at is not None


def test_bad_item_is_skipped_and_run_succeeds(database: sessionmaker[Session]) -> None:
    run_id = run_scraper(
        FakeScraper(
            ["bad-detail", "bad-validation", "good"],
            failures={"bad-detail"},
            invalid_items={"bad-validation"},
        ),
        source_id(database),
        database,
    )
    assert run_id is not None
    run = run_status(database, run_id)
    assert run.status == "success"
    assert run.items_found == 3
    assert run.items_new == 1
    assert "detail failed for bad-detail" in (run.error_text or "")
    assert "absolute http or https URL" in (run.error_text or "")

    with pytest.raises(RuntimeError, match="Every listed item failed"):
        run_scraper(FakeScraper(["only-bad"], failures={"only-bad"}), source_id(database), database)
    with database() as session:
        runs = session.scalars(select(ScraperRun).order_by(ScraperRun.id)).all()
        assert [run.status for run in runs] == ["success", "failed"]


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        HackathonIn(
            external_id="event",
            title="Event",
            url="https://example.test",
            start_at=datetime(2026, 1, 1),
        )


def test_input_validation_matches_database_checks() -> None:
    with pytest.raises(ValidationError, match="http or https"):
        HackathonIn(external_id="x", title="X", url="ftp://example.test")
    with pytest.raises(ValidationError, match="team_min"):
        HackathonIn(external_id="x", title="X", url="https://example.test", team_min=0)
    with pytest.raises(ValidationError, match="amount_inr"):
        PrizeIn(label="Cash", amount_inr=-1, kind="cash")
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        HackathonIn.model_validate(
            {"external_id": "x", "title": "X", "url": "https://example.test", "source_id": 7}
        )


def test_money_rounding_rejects_numeric_overflow() -> None:
    with pytest.raises(ValidationError, match=r"amount_inr must be less than 10\*\*10"):
        PrizeIn(label="Cash", amount_inr=Decimal("9999999999.999"), kind="cash")
    with pytest.raises(ValidationError, match=r"entry_fee_inr must be less than 10\*\*10"):
        HackathonIn(
            external_id="event",
            title="Event",
            url="https://example.test",
            entry_fee_inr=Decimal("9999999999.999"),
        )


def test_unlock_failure_invalidates_and_closes_lock_session() -> None:
    lock_session = Mock(spec=Session)
    lock_session.execute.side_effect = RuntimeError("connection lost")

    _release_advisory_lock(lock_session, 123, 1, acquired=True)

    lock_session.invalidate.assert_called_once_with()
    lock_session.close.assert_called_once_with()


def test_oversized_external_id_is_skipped_and_run_succeeds(
    database: sessionmaker[Session],
) -> None:
    run_id = run_scraper(
        FakeScraper(["too-long", "valid"], external_ids={"too-long": "x" * 256}),
        source_id(database),
        database,
    )

    assert run_id is not None
    run = run_status(database, run_id)
    assert run.status == "success"
    assert run.items_new == 1
    assert "external_id must be at most 255 characters" in (run.error_text or "")
    with database() as session:
        assert session.scalar(select(func.count()).select_from(Hackathon)) == 1


def test_nul_characters_are_stripped_from_strings_and_nested_json() -> None:
    hackathon = HackathonIn(
        external_id="ev\x00ent",
        title="Hack\x00athon",
        url="https://example.test/e\x00vent",
        description="A\x00B",
        tracks={"na\x00me": ["va\x00lue"]},
        sponsors={"group": [{"name": "Co\x00mpany"}]},
        prizes=[
            PrizeIn(label="Ca\x00sh", amount_inr=Decimal("1"), kind="cash", raw_text="R\x00aw")
        ],
    )

    assert hackathon.external_id == "event"
    assert hackathon.title == "Hackathon"
    assert hackathon.url == "https://example.test/event"
    assert hackathon.description == "AB"
    assert hackathon.tracks == {"name": ["value"]}
    assert hackathon.sponsors == {"group": [{"name": "Company"}]}
    assert hackathon.prizes[0].label == "Cash"
    assert hackathon.prizes[0].raw_text == "Raw"


def test_overlapping_syncs_do_not_both_run(database: sessionmaker[Session]) -> None:
    entered = threading.Event()
    release = threading.Event()
    scraper = FakeScraper(["event"], entered=entered, release=release)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(run_scraper, scraper, source_id(database), database)
        assert entered.wait(timeout=5)
        assert run_scraper(FakeScraper(["other"]), source_id(database), database) is None
        release.set()
        assert first.result(timeout=5) is not None
    with database() as session:
        assert session.scalar(select(func.count()).select_from(ScraperRun)) == 1


def test_success_then_failure_preserves_last_success(database: sessionmaker[Session]) -> None:
    source = source_id(database)
    assert run_scraper(FakeScraper(["event"]), source, database) is not None
    with database() as session:
        previous = session.get(Source, source).last_success_at  # type: ignore[union-attr]

    with pytest.raises(RuntimeError, match="listing unavailable"):
        run_scraper(
            FakeScraper(listing_error=RuntimeError("listing unavailable")), source, database
        )

    with database() as session:
        current = session.get(Source, source)
        assert current is not None
        assert current.last_success_at == previous
        assert current.scraper_status == "failed"
