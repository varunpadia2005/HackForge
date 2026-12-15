from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorDetail(ApiModel):
    code: str
    message: str
    details: dict[str, Any] | list[Any] | None = None


class ErrorResponse(ApiModel):
    error: ErrorDetail
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "error": {
                        "code": "not_implemented",
                        "message": "This endpoint is not implemented yet.",
                    }
                }
            ]
        }
    )


class Signal(ApiModel):
    name: str
    weight: int
    passed: bool
    reason: str


class Legitimacy(ApiModel):
    score: int = Field(ge=0, le=100)
    rubric_version: str
    signals: list[Signal]


class Prize(ApiModel):
    label: str
    amount_inr: float | None
    kind: Literal["cash", "credits", "voucher", "swag", "other"]
    raw_text: str | None = None
    is_approximate: bool = False


class Sponsor(ApiModel):
    name: str
    url: str | None


class Hackathon(ApiModel):
    id: int
    source_id: int
    source_name: str
    external_id: str
    title: str
    url: str
    organizer: str | None
    mode: Literal["online", "offline", "hybrid"] | None
    city: str | None
    start_at: datetime | None
    end_at: datetime | None
    registration_deadline: datetime | None
    team_min: int | None
    team_max: int | None
    entry_fee_inr: float | None
    student_only: bool | None
    # The read layer must normalize stored tracks JSON (dict or list) into a list of objects.
    tracks: list[dict[str, Any]] | None
    description: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    # The read layer must normalize stored sponsors JSON (dict or list) into Sponsor objects.
    sponsors: list[Sponsor] | None
    judging_criteria: str | None
    participants_count: int | None
    winning_teams_count: int | None
    prizes: list[Prize]
    cash_total_inr: float | None
    non_cash_total_inr: float | None
    prize_pool_text: str | None
    legitimacy: Legitimacy | None
    prize_per_team_estimate: float | None
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "id": 42,
                    "source_id": 1,
                    "source_name": "Devpost",
                    "external_id": "climate-build-2026",
                    "title": "Climate Build 2026",
                    "url": "https://climate-build.example.org",
                    "organizer": "Green Future Labs",
                    "mode": "hybrid",
                    "city": "Bengaluru",
                    "start_at": "2026-08-14T09:00:00Z",
                    "end_at": "2026-08-16T18:00:00Z",
                    "registration_deadline": "2026-08-10T23:59:00Z",
                    "team_min": 1,
                    "team_max": 4,
                    "entry_fee_inr": 0,
                    "student_only": False,
                    "tracks": [
                        {"name": "Clean energy", "problem_statement": "Improve grid flexibility."}
                    ],
                    "description": "Build practical climate technology.",
                    "first_seen_at": "2026-06-01T10:00:00Z",
                    "last_seen_at": "2026-06-02T10:00:00Z",
                    "sponsors": [{"name": "SolarWorks", "url": None}],
                    "judging_criteria": "Impact, feasibility, and demo quality.",
                    "participants_count": 240,
                    "winning_teams_count": 3,
                    "prizes": [
                        {
                            "label": "Grand prize",
                            "amount_inr": 100000,
                            "kind": "cash",
                            "raw_text": "INR 1 lakh",
                            "is_approximate": False,
                        },
                        {
                            "label": "Cloud credits",
                            "amount_inr": 25000,
                            "kind": "credits",
                            "raw_text": "₹25,000 credits",
                            "is_approximate": False,
                        },
                    ],
                    "cash_total_inr": 100000,
                    "non_cash_total_inr": 25000,
                    "prize_pool_text": None,
                    "legitimacy": {
                        "score": 85,
                        "rubric_version": "v1",
                        "signals": [
                            {
                                "name": "free_entry",
                                "weight": 15,
                                "passed": True,
                                "reason": "Entry is free.",
                            }
                        ],
                    },
                    "prize_per_team_estimate": 41666.67,
                }
            ]
        },
    )


class ListEnvelope(ApiModel):
    items: list[Any]
    next_cursor: str | None
    total_estimate: int | None


class HackathonList(ListEnvelope):
    items: list[Hackathon]
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [Hackathon.model_json_schema()["examples"][0]],
                    "next_cursor": "eyJpZCI6NDJ9",
                    "total_estimate": 125,
                }
            ]
        }
    )


class IdeaKind(StrEnum):
    direct = "direct"
    remix = "remix"


class CriticScores(ApiModel):
    novelty: int = Field(ge=1, le=5)
    feasibility: int = Field(ge=1, le=5)
    track_fit: int = Field(ge=1, le=5)
    demo_ability: int = Field(ge=1, le=5)


class MvpScope(ApiModel):
    build: list[str]
    mock: list[str]


class IdeaBlueprint(ApiModel):
    id: int
    hackathon_id: int | None
    hackathon_title: str | None
    title: str
    hook: str
    user_flow: list[str]
    core_features: list[str]
    mvp_scope: MvpScope
    stack: list[str]
    sponsor_apis_used: list[str]
    risks: list[str]
    critic_scores: CriticScores
    kind: IdeaKind
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": 501,
                    "hackathon_id": 42,
                    "hackathon_title": "Climate Build 2026",
                    "title": "GridFlex",
                    "hook": "Turn rooftop solar forecasts into a neighborhood battery schedule.",
                    "user_flow": [
                        "Connect a sample meter",
                        "View tomorrow's surplus",
                        "Accept a battery schedule",
                    ],
                    "core_features": ["Solar generation forecast", "Shared battery dispatch"],
                    "mvp_scope": {
                        "build": ["Forecast dashboard", "Dispatch optimizer"],
                        "mock": ["Utility meter feed"],
                    },
                    "stack": ["FastAPI", "React", "PostgreSQL"],
                    "sponsor_apis_used": ["SolarWorks Forecast API"],
                    "risks": ["Forecast quality depends on sample data"],
                    "critic_scores": {
                        "novelty": 4,
                        "feasibility": 5,
                        "track_fit": 5,
                        "demo_ability": 4,
                    },
                    "kind": "direct",
                }
            ]
        }
    )


class IdeaList(ListEnvelope):
    items: list[IdeaBlueprint]
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [IdeaBlueprint.model_json_schema()["examples"][0]],
                    "next_cursor": None,
                    "total_estimate": 1,
                }
            ]
        }
    )


class IdeaJobStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class IdeaJob(ApiModel):
    id: int
    hackathon_id: int | None
    source_url: str | None
    hackathon_title: str | None
    status: IdeaJobStatus
    ideas: list[IdeaBlueprint] | None = Field(description="Results once the job succeeds.")
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": 8001,
                    "hackathon_id": 42,
                    "source_url": None,
                    "hackathon_title": "Climate Build 2026",
                    "status": "running",
                    "ideas": None,
                    "error_message": None,
                    "started_at": "2026-06-02T10:00:00Z",
                    "finished_at": None,
                },
                {
                    "id": 8002,
                    "hackathon_id": None,
                    "source_url": "https://climate-build.example.org",
                    "hackathon_title": "Climate Build 2026",
                    "status": "succeeded",
                    "ideas": [
                        {**IdeaBlueprint.model_json_schema()["examples"][0], "hackathon_id": None}
                    ],
                    "error_message": None,
                    "started_at": "2026-06-02T10:00:00Z",
                    "finished_at": "2026-06-02T10:01:00Z",
                },
            ]
        }
    )


class IdeaJobAccepted(ApiModel):
    job_id: int
    status: IdeaJobStatus
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"job_id": 8001, "status": "queued"}]}
    )


class GenerateFromUrlRequest(ApiModel):
    url: str


class VaultStatus(StrEnum):
    saved = "saved"
    applied = "applied"
    won = "won"
    lost = "lost"


class VaultAdd(ApiModel):
    idea_id: int
    note: str | None = None


class VaultStatusUpdate(ApiModel):
    status: VaultStatus


class VaultItem(ApiModel):
    id: int
    idea: IdeaBlueprint
    note: str | None
    status: VaultStatus
    created_at: datetime
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": 900,
                    "idea": IdeaBlueprint.model_json_schema()["examples"][0],
                    "note": "Ask Maya to review the prototype.",
                    "status": "saved",
                    "created_at": "2026-06-02T10:30:00Z",
                }
            ]
        }
    )


class VaultList(ListEnvelope):
    items: list[VaultItem]
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [VaultItem.model_json_schema()["examples"][0]],
                    "next_cursor": None,
                    "total_estimate": 3,
                }
            ]
        }
    )


class DeleteResult(ApiModel):
    deleted: bool
    model_config = ConfigDict(json_schema_extra={"examples": [{"deleted": True}]})


class SourceHealth(ApiModel):
    name: str
    scraper_status: Literal["pending", "healthy", "failed"]
    last_success_at: datetime | None
    last_run_status: Literal["running", "success", "failed"] | None
    items_found: int
    is_stale: bool


class SourceHealthList(ApiModel):
    items: list[SourceHealth]
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [
                        {
                            "name": "Devpost",
                            "scraper_status": "healthy",
                            "last_success_at": "2026-06-02T09:00:00Z",
                            "last_run_status": "success",
                            "items_found": 64,
                            "is_stale": False,
                        }
                    ]
                }
            ]
        }
    )
