"""Quiz DTOs. Public items never carry answers; private questions are plain dicts (see bank.py)."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")]
QType = Literal["single", "truefalse", "ordering", "matching", "short"]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NextRequest(RequestModel):
    chapter_id: UUID
    session_id: Identifier | None = None
    user_id: Identifier = "demo"
    max_questions: Annotated[int, Field(ge=1, le=10)] = 5
    pass_threshold: Annotated[float, Field(ge=0, le=1)] | None = None
    retry: bool = False  # prefer questions this user has not seen in earlier sessions
    review_chapter_ids: list[UUID] = Field(default_factory=list, max_length=3)  # spaced review: 1-2 questions from earlier sections


class GradeRequest(RequestModel):
    chapter_id: UUID
    question_id: Identifier
    session_id: Identifier | None = None
    user_id: Identifier = "demo"
    selected_index: StrictInt | None = None          # single
    selected_bool: StrictBool | None = None          # truefalse
    order: list[str] | None = Field(default=None, max_length=12)           # ordering: item texts in learner's order
    pairs: dict[str, str] | None = Field(default=None, max_length=12)      # matching: left text -> right text
    text: Annotated[str, Field(max_length=2000)] | None = None             # short answer
    practice: bool = False   # inline (embedded) check: recorded as practice, not scored


class InlineRequest(RequestModel):
    chapter_id: UUID
    concept_id: Identifier | None = None
    limit: Annotated[int, Field(ge=1, le=4)] = 2


class QuizItem(BaseModel):
    id: Identifier
    type: QType
    prompt: str
    options: list[str] = []      # single
    items: list[str] = []        # ordering (shuffled)
    left: list[str] = []         # matching
    right: list[str] = []        # matching (shuffled)
    concept_id: str
    concept_name: str
    difficulty: Annotated[int, Field(ge=1, le=3)]
    source_page: int
    section_id: str | None = None
    variant_of: str | None = None
    points: int


class Progress(BaseModel):
    answered: int
    correct: int
    total: int
    level: int
    streak: int
    combo: int
    score: float          # 0..1 so far
    points: int


class Summary(BaseModel):
    score: float                      # fraction of questions correct (partial credit allowed)
    passed: bool
    pass_threshold: float
    attempts: int                     # sessions this user has taken for this chapter, including this one
    points: int
    best_combo: int
    concepts: list[dict]              # [{concept_id, concept_name, correct, total, mastered}]
    weak_concepts: list[str]


class NextResponse(BaseModel):
    done: bool
    item: QuizItem | None = None
    progress: Progress
    summary: Summary | None = None
    session_id: str


class SourceRef(BaseModel):
    page: int
    section_id: str | None = None
    excerpt: str
    panel_id: str | None = None


class GradeResponse(BaseModel):
    correct: bool
    score: float
    grader: Literal["exact", "keyword", "llm"]
    feedback: str
    explanation: str
    correct_answer: str
    concept_id: str
    concept_name: str
    source: SourceRef
    progress: Progress | None = None
    points_earned: int
    session_id: str


class InlineResponse(BaseModel):
    items: list[QuizItem]
