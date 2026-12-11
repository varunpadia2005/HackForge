"""Shared scraper contract, validation, and database run recorder."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, func, literal_column, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.models import (
    Hackathon,
    HackathonMode,
    HackathonPrize,
    PrizeKind,
    ScraperRun,
    Source,
)
from apps.scrapers.http import ScraperHttp

logger = logging.getLogger(__name__)
_ERROR_TEXT_LIMIT = 4000
_INT32_MAX = 2**31 - 1
_NUMERIC_12_2_LIMIT = Decimal(10**10)


class PrizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    amount_inr: Decimal | None = None
    kind: PrizeKind
    raw_text: str | None = None
    is_approximate: bool = False

    @field_validator("amount_inr")
    @classmethod
    def nonnegative_amount(cls, value: Decimal | None) -> Decimal | None:
        value = _round_money(value)
        if value is not None and value < 0:
            raise ValueError("amount_inr must be non-negative")
        if value is not None and value >= _NUMERIC_12_2_LIMIT:
            raise ValueError("amount_inr must be less than 10**10")
        return value

    @field_validator("label", "raw_text", mode="before")
    @classmethod
    def strip_nuls(cls, value: object) -> object:
        return _strip_nuls(value)


class HackathonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str
    title: str
    url: str
    organizer: str | None = None
    mode: HackathonMode | None = None
    city: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    registration_deadline: datetime | None = None
    team_min: int | None = None
    team_max: int | None = None
    entry_fee_inr: Decimal | None = None
    student_only: bool | None = None
    tracks: dict[str, object] | list[object] | None = None
    description: str | None = None
    raw_hash: str | None = None
    sponsors: dict[str, object] | list[object] | None = None
    judging_criteria: str | None = None
    participants_count: int | None = None
    winning_teams_count: int | None = None
    prizes: list[PrizeIn] = Field(default_factory=list)

    @field_validator("external_id")
    @classmethod
    def valid_external_id(cls, value: str) -> str:
        value = value.replace("\x00", "")
        if not value.strip():
            raise ValueError("external_id must not be empty")
        if len(value) > 255:
            raise ValueError("external_id must be at most 255 characters")
        return value

    @field_validator("title")
    @classmethod
    def nonempty_title(cls, value: str) -> str:
        value = value.replace("\x00", "")
        if not value.strip():
            raise ValueError("title must not be empty")
        return value

    @field_validator(
        "url",
        "organizer",
        "city",
        "description",
        "raw_hash",
        "judging_criteria",
        mode="before",
    )
    @classmethod
    def strip_string_nuls(cls, value: object) -> object:
        return _strip_nuls(value)

    @field_validator("tracks", "sponsors", mode="before")
    @classmethod
    def strip_json_nuls(cls, value: object) -> object:
        return _strip_nuls(value)

    @field_validator("url")
    @classmethod
    def require_http_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("url must be an absolute http or https URL")
        return value

    @field_validator("entry_fee_inr")
    @classmethod
    def round_entry_fee(cls, value: Decimal | None) -> Decimal | None:
        return _round_money(value)

    @field_validator("start_at", "end_at", "registration_deadline")
    @classmethod
    def require_aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def enforce_database_checks(self) -> HackathonIn:
        if self.team_min is not None and self.team_min < 1:
            raise ValueError("team_min must be at least 1")
        for field_name in ("team_min", "team_max", "participants_count", "winning_teams_count"):
            value = getattr(self, field_name)
            if value is not None and value > _INT32_MAX:
                raise ValueError(f"{field_name} must be at most {_INT32_MAX}")
        if (
            self.team_min is not None
            and self.team_max is not None
            and self.team_max < self.team_min
        ):
            raise ValueError("team_max must be at least team_min")
        if self.start_at is not None and self.end_at is not None and self.end_at < self.start_at:
            raise ValueError("end_at must be at or after start_at")
        if self.entry_fee_inr is not None and self.entry_fee_inr < 0:
            raise ValueError("entry_fee_inr must be non-negative")
        if self.entry_fee_inr is not None and self.entry_fee_inr >= _NUMERIC_12_2_LIMIT:
            raise ValueError("entry_fee_inr must be less than 10**10")
        for field_name in ("participants_count", "winning_teams_count"):
            value = getattr(self, field_name)
            if value is not None and value < 0:
                raise ValueError(f"{field_name} must be non-negative")
        return self


class Scraper[ListingT, DetailT](ABC):
    def __init__(self, http: ScraperHttp | None = None) -> None:
        self.http = http or ScraperHttp()

    @abstractmethod
    def fetch_listing(self) -> Iterable[ListingT]:
        """Fetch listing entries from a source."""

    @abstractmethod
    def fetch_detail(self, item: ListingT) -> DetailT:
        """Fetch one listing entry's detail payload."""

    @abstractmethod
    def normalize(self, raw: DetailT) -> HackathonIn:
        """Convert a source payload into the database input contract."""


def run_scraper[ListingT, DetailT](
    scraper: Scraper[ListingT, DetailT],
    source_id: int,
    session_factory: sessionmaker[Session],
    *,
    min_items: int = 1,
) -> int | None:
    """Run one source sync; return its run ID, or None when another sync owns the lock."""
    if min_items < 1:
        raise ValueError("min_items must be at least 1")

    lock_key = _source_lock_key(source_id)
    lock_session = session_factory()
    acquired = False
    run_id: int | None = None
    found = 0
    new = 0
    item_errors: list[str] = []
    try:
        acquired = bool(
            lock_session.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key})
        )
        if not acquired:
            logger.warning(
                "Scraper sync skipped because source lock is held", extra={"source_id": source_id}
            )
            return None

        with session_factory.begin() as session:
            session.execute(
                update(ScraperRun)
                .where(ScraperRun.source_id == source_id, ScraperRun.status == "running")
                .values(status="failed", error_text="interrupted", finished_at=datetime.now(UTC))
            )
            run = ScraperRun(source_id=source_id)
            session.add(run)
            session.flush()
            run_id = run.id

        items = list(scraper.fetch_listing())
        found = len(items)
        if found < min_items:
            raise RuntimeError(f"Listing returned {found} items; minimum required is {min_items}")

        for index, item in enumerate(items):
            try:
                normalized = scraper.normalize(scraper.fetch_detail(item))
            except Exception as exc:
                summary = f"item {index + 1}: {type(exc).__name__}: {exc}"
                item_errors.append(summary)
                logger.exception(
                    "Scraper item skipped", extra={"source_id": source_id, "item_index": index}
                )
                continue
            new += _upsert_hackathon(session_factory, source_id, normalized)

        if len(item_errors) == found:
            raise RuntimeError("Every listed item failed: " + "; ".join(item_errors))

        finished = datetime.now(UTC)
        errors = _truncate_errors(item_errors)
        with session_factory.begin() as session:
            session.execute(
                update(ScraperRun)
                .where(ScraperRun.id == run_id)
                .values(
                    status="success",
                    items_found=found,
                    items_new=new,
                    error_text=errors,
                    finished_at=finished,
                )
            )
            session.execute(
                update(Source)
                .where(Source.id == source_id)
                .values(scraper_status="healthy", last_success_at=finished)
            )
        return run_id
    except Exception as exc:
        logger.exception("Scraper run failed", extra={"source_id": source_id, "run_id": run_id})
        if run_id is not None:
            error = _truncate_errors([str(exc), *item_errors])
            with session_factory.begin() as session:
                session.execute(
                    update(ScraperRun)
                    .where(ScraperRun.id == run_id)
                    .values(
                        status="failed",
                        items_found=found,
                        items_new=new,
                        error_text=error,
                        finished_at=datetime.now(UTC),
                    )
                )
                session.execute(
                    update(Source).where(Source.id == source_id).values(scraper_status="failed")
                )
        raise
    finally:
        _release_advisory_lock(lock_session, lock_key, source_id, acquired=acquired)


def _upsert_hackathon(
    session_factory: sessionmaker[Session], source_id: int, data: HackathonIn
) -> int:
    values = data.model_dump(exclude={"prizes"}, exclude_unset=True)
    values["source_id"] = source_id
    statement = (
        insert(Hackathon)
        .values(**values)
        .on_conflict_do_update(
            index_elements=[Hackathon.source_id, Hackathon.external_id],
            set_={"last_seen_at": func.now(), **values},
        )
        # PostgreSQL marks inserted tuples with xmax=0, distinguishing inserts from updates.
        # test_repeated_sync_upserts_one_hackathon_and_replaces_prizes guards this count.
        .returning(Hackathon.id, literal_column("(xmax = 0)").label("inserted"))
    )
    with session_factory.begin() as session:
        result = session.execute(statement).one()
        hackathon_id = int(result.id)
        session.execute(delete(HackathonPrize).where(HackathonPrize.hackathon_id == hackathon_id))
        session.add_all(
            HackathonPrize(hackathon_id=hackathon_id, **prize.model_dump()) for prize in data.prizes
        )
        return int(bool(result.inserted))


def _source_lock_key(source_id: int) -> int:
    digest = sha256(f"hackforge:scraper:{source_id}".encode()).digest()[:8]
    return int.from_bytes(digest, byteorder="big", signed=True)


def _truncate_errors(errors: list[str]) -> str:
    return "; ".join(errors)[:_ERROR_TEXT_LIMIT]


def _round_money(value: Decimal | None) -> Decimal | None:
    if value is not None:
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return None


def _release_advisory_lock(
    lock_session: Session, lock_key: int, source_id: int, *, acquired: bool
) -> None:
    try:
        if acquired:
            lock_session.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})
            lock_session.commit()
    except Exception:
        logger.exception("Failed to release scraper source lock", extra={"source_id": source_id})
        try:
            lock_session.invalidate()
        except Exception:
            logger.exception("Failed to invalidate scraper lock session")
    finally:
        try:
            lock_session.close()
        except Exception:
            logger.exception("Failed to close scraper lock session")


def _strip_nuls(value: object) -> object:
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_strip_nuls(item) for item in value]
    if isinstance(value, dict):
        return {_strip_nuls(key): _strip_nuls(item) for key, item in value.items()}
    return value
