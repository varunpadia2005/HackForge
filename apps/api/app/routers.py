from datetime import datetime
from typing import Annotated, Any, Literal, NoReturn

from fastapi import APIRouter, Cookie, HTTPException, Query, status

from apps.api.app.schemas import (
    DeleteResult,
    ErrorResponse,
    GenerateFromUrlRequest,
    Hackathon,
    HackathonList,
    IdeaJob,
    IdeaJobAccepted,
    IdeaList,
    SourceHealthList,
    VaultAdd,
    VaultItem,
    VaultList,
    VaultStatusUpdate,
)

router = APIRouter()
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    500: {"model": ErrorResponse, "description": "Internal server error"},
    404: {"model": ErrorResponse, "description": "Resource not found"},
    422: {"model": ErrorResponse, "description": "Invalid request"},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
    501: {"model": ErrorResponse, "description": "Endpoint not implemented"},
}


def not_implemented() -> NoReturn:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="This endpoint is not implemented yet."
    )


@router.get("/hackathons", response_model=HackathonList, responses=ERROR_RESPONSES)
def list_hackathons(
    mode: Literal["online", "offline", "hybrid"] | None = None,
    city: str | None = None,
    free_only: bool | None = None,
    student_eligible: bool | None = None,
    team_size: int | None = Query(default=None, ge=1),
    min_cash_prize: float | None = Query(default=None, ge=0),
    min_score: int | None = Query(default=None, ge=0, le=100),
    deadline_before: datetime | None = None,
    include_closed: bool = False,
    q: str | None = Query(default=None, description="Text query"),
    sort: Literal["score", "deadline", "cash_prize"] = "score",
    cursor: str | None = Query(default=None, description="Opaque pagination cursor"),
    limit: int = Query(default=20, ge=1, le=100),
) -> HackathonList:
    not_implemented()


@router.get("/hackathons/{hackathon_id}", response_model=Hackathon, responses=ERROR_RESPONSES)
def get_hackathon(hackathon_id: int) -> Hackathon:
    not_implemented()


@router.post(
    "/hackathons/{hackathon_id}/ideas",
    response_model=IdeaJobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=ERROR_RESPONSES,
)
def generate_hackathon_ideas(hackathon_id: int) -> IdeaJobAccepted:
    not_implemented()


@router.post(
    "/ideas/from-url",
    response_model=IdeaJobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=ERROR_RESPONSES,
)
def generate_ideas_from_url(request: GenerateFromUrlRequest) -> IdeaJobAccepted:
    not_implemented()


@router.get("/idea-jobs/{job_id}", response_model=IdeaJob, responses=ERROR_RESPONSES)
def get_idea_job(job_id: int) -> IdeaJob:
    not_implemented()


@router.get("/hackathons/{hackathon_id}/ideas", response_model=IdeaList, responses=ERROR_RESPONSES)
def list_hackathon_ideas(hackathon_id: int) -> IdeaList:
    not_implemented()


@router.get("/vault", response_model=VaultList, responses=ERROR_RESPONSES)
def list_vault(
    device_id: Annotated[str, Cookie(description="Anonymous device identifier")],
    cursor: str | None = Query(default=None, description="Opaque pagination cursor"),
    limit: int = Query(default=20, ge=1, le=100),
) -> VaultList:
    not_implemented()


@router.post("/vault", response_model=VaultItem, status_code=201, responses=ERROR_RESPONSES)
def add_to_vault(
    item: VaultAdd,
    device_id: Annotated[str, Cookie(description="Anonymous device identifier")],
) -> VaultItem:
    not_implemented()


@router.patch("/vault/{item_id}", response_model=VaultItem, responses=ERROR_RESPONSES)
def update_vault_status(
    item_id: int,
    update: VaultStatusUpdate,
    device_id: Annotated[str, Cookie(description="Anonymous device identifier")],
) -> VaultItem:
    not_implemented()


@router.delete("/vault/{item_id}", response_model=DeleteResult, responses=ERROR_RESPONSES)
def delete_vault_item(
    item_id: int,
    device_id: Annotated[str, Cookie(description="Anonymous device identifier")],
) -> DeleteResult:
    not_implemented()


@router.get("/sources/health", response_model=SourceHealthList, responses=ERROR_RESPONSES)
def sources_health() -> SourceHealthList:
    not_implemented()
