import logging
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from ..services.errors import ServiceError
from .service import ProgressService

log = logging.getLogger("app.progress")
router = APIRouter(prefix="/api", tags=["progress"])
LEARNER_RE = re.compile(r"^[A-Za-z0-9_-]{6,80}$")
Pct = Annotated[float, Field(ge=0, le=100)]


class ModeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["free", "mandatory"]


class SectionProgressBody(BaseModel):
    """read_pct and quiz_score are 0-100. quiz_kind 'practice' is recorded but never scored."""
    model_config = ConfigDict(extra="ignore")
    read_pct: Pct | None = None
    quiz_score: Pct | None = None
    quiz_passed: bool | None = None
    quiz_kind: Literal["final", "practice"] = "final"
    has_quiz: bool | None = None
    attempts: int | None = None  # accepted from the Quiz component's onComplete, informational
    concepts: list[str | dict] | None = Field(default=None, max_length=50)
    time_spent_sec: Annotated[int, Field(ge=0, le=86400)] | None = None


class ConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sequential: bool | None = None
    module_prereqs: dict[str, list[str]] | None = None
    read_threshold: Pct | None = None
    pass_score: Pct | None = None
    deadline: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    deadline_reminders: bool | None = None
    daily_goal_sections: Annotated[int, Field(ge=1, le=50)] | None = None


def service(request: Request) -> ProgressService:
    state = request.app.state
    if getattr(state, "progress", None) is None:
        state.progress = ProgressService(state.database)
    return state.progress


def learner(value: str | None) -> str:
    if not value:
        return "anonymous"
    if not LEARNER_RE.match(value):
        raise ServiceError(422, "X-Learner-Id must be 6-80 characters of letters, digits, '_' or '-'.")
    return value


@router.get("/documents/{document_id}/progress")
def get_progress(document_id: str, request: Request, x_learner_id: str | None = Header(None), x_timezone: str | None = Header(None)):
    return service(request).progress(learner(x_learner_id), document_id, x_timezone)


@router.put("/documents/{document_id}/progress/mode")
def put_mode(document_id: str, body: ModeBody, request: Request, x_learner_id: str | None = Header(None), x_timezone: str | None = Header(None)):
    return service(request).set_mode(learner(x_learner_id), document_id, body.mode, x_timezone)


@router.get("/documents/{document_id}/progress/config")
def get_config(document_id: str, request: Request):
    return service(request).config(document_id)


@router.put("/documents/{document_id}/progress/config")
def put_config(document_id: str, body: ConfigBody, request: Request):
    return service(request).set_config(document_id, body.model_dump(exclude_none=True))


@router.post("/documents/{document_id}/sections/{section_id}/progress")
def post_section_progress(document_id: str, section_id: str, body: SectionProgressBody, request: Request,
                          x_learner_id: str | None = Header(None), x_timezone: str | None = Header(None)):
    return service(request).record(learner(x_learner_id), document_id, section_id, body.model_dump(), x_timezone)


@router.get("/documents/{document_id}/modules/{module_id}/result")
def get_module_result(document_id: str, module_id: str, request: Request, x_learner_id: str | None = Header(None)):
    return service(request).module_result(learner(x_learner_id), document_id, module_id)


@router.get("/me/stats")
def get_stats(request: Request, x_learner_id: str | None = Header(None), x_timezone: str | None = Header(None)):
    return service(request).stats(learner(x_learner_id), x_timezone)
