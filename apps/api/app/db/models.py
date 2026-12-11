from datetime import datetime
from decimal import Decimal
from enum import Enum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.app.db.base import Base


class HackathonMode(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    HYBRID = "hybrid"


class PrizeKind(str, Enum):
    CASH = "cash"
    CREDITS = "credits"
    VOUCHER = "voucher"
    SWAG = "swag"
    OTHER = "other"


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("base_url"),
        sa.CheckConstraint(
            "scraper_status IN ('pending', 'healthy', 'failed')", name="scraper_status_values"
        ),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    base_url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    scraper_status: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, default="pending", server_default="pending"
    )
    last_success_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class ScraperRun(Base):
    __tablename__ = "scraper_runs"
    __table_args__ = (
        sa.CheckConstraint("status IN ('running', 'success', 'failed')", name="status_values"),
        sa.CheckConstraint("items_found >= 0", name="items_found_nonnegative"),
        sa.CheckConstraint("items_new >= 0", name="items_new_nonnegative"),
        sa.Index(None, "source_id"),
        sa.Index(None, "started_at"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    source_id: Mapped[int] = mapped_column(sa.ForeignKey("sources.id"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, default="running", server_default="running"
    )
    items_found: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    items_new: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    error_text: Mapped[str | None] = mapped_column(sa.Text)


class Hackathon(Base):
    __tablename__ = "hackathons"
    __table_args__ = (
        sa.UniqueConstraint("source_id", "external_id"),
        sa.CheckConstraint("team_min >= 1", name="team_min_gte_1"),
        sa.CheckConstraint(
            "team_min IS NULL OR team_max IS NULL OR team_max >= team_min", name="team_max_gte_min"
        ),
        sa.CheckConstraint(
            "start_at IS NULL OR end_at IS NULL OR end_at >= start_at", name="end_at_gte_start_at"
        ),
        sa.CheckConstraint("entry_fee_inr >= 0", name="entry_fee_nonnegative"),
        sa.CheckConstraint("participants_count >= 0", name="participants_count_nonnegative"),
        sa.CheckConstraint("winning_teams_count >= 0", name="winning_teams_count_nonnegative"),
        sa.Index(None, "start_at"),
        sa.Index(None, "registration_deadline"),
        sa.Index(None, "organizer"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    source_id: Mapped[int] = mapped_column(sa.ForeignKey("sources.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    organizer: Mapped[str | None] = mapped_column(sa.Text)
    mode: Mapped[HackathonMode | None] = mapped_column(
        sa.Enum(
            HackathonMode,
            name="hackathon_mode",
            values_callable=lambda members: [member.value for member in members],
        )
    )
    city: Mapped[str | None] = mapped_column(sa.Text)
    start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    registration_deadline: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    team_min: Mapped[int | None] = mapped_column(sa.Integer)
    team_max: Mapped[int | None] = mapped_column(sa.Integer)
    entry_fee_inr: Mapped[Decimal | None] = mapped_column(sa.Numeric(12, 2))
    student_only: Mapped[bool | None] = mapped_column(sa.Boolean)
    tracks: Mapped[dict[str, object] | list[object] | None] = mapped_column(JSONB)
    description: Mapped[str | None] = mapped_column(sa.Text)
    raw_hash: Mapped[str | None] = mapped_column(sa.Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    sponsors: Mapped[dict[str, object] | list[object] | None] = mapped_column(JSONB)
    judging_criteria: Mapped[str | None] = mapped_column(sa.Text)
    participants_count: Mapped[int | None] = mapped_column(sa.Integer)
    winning_teams_count: Mapped[int | None] = mapped_column(sa.Integer)


class HackathonPrize(Base):
    __tablename__ = "hackathon_prizes"
    __table_args__ = (
        sa.CheckConstraint("amount_inr >= 0", name="amount_nonnegative"),
        sa.Index(None, "hackathon_id"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    hackathon_id: Mapped[int] = mapped_column(
        sa.ForeignKey("hackathons.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(sa.Text, nullable=False)
    amount_inr: Mapped[Decimal | None] = mapped_column(sa.Numeric(12, 2))
    kind: Mapped[PrizeKind] = mapped_column(
        sa.Enum(
            PrizeKind,
            name="prize_kind",
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    raw_text: Mapped[str | None] = mapped_column(sa.Text)
    is_approximate: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default="false"
    )
