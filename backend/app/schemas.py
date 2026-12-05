"""v1 public DTOs and separate private generation DTOs. No ORM objects cross the API."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")]
Text = Annotated[str, Field(min_length=1)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GenerateRequest(RequestModel):
    document_id: UUID
    genre: Annotated[str, Field(min_length=1, max_length=80)] = "fantasy"
    difficulty: Annotated[str, Field(min_length=1, max_length=80)] = "beginner"


class AnswerRequest(RequestModel):
    chapter_id: UUID
    quiz_id: Identifier
    selected_index: Annotated[StrictInt, Field(ge=0)]


class ErrorResponse(BaseModel):
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class UploadResponse(BaseModel):
    document_id: UUID
    title: str
    page_count: int
    truncated: bool


class Concept(BaseModel):
    id: Identifier
    name: Text
    explanation: Text
    source_page: Annotated[int, Field(ge=1, strict=True)]
    source_excerpt: Text


class Character(BaseModel):
    id: Identifier
    name: Text
    description: Text


class Dialogue(BaseModel):
    speaker: Text
    text: Text


class Source(BaseModel):
    """Verbatim textbook quote a panel is built on; the reader links it back to the page."""
    model_config = ConfigDict(extra="ignore")
    page: int
    section_id: str = ""
    quote: str = ""
    paragraph_id: str = ""
    verified: bool = True


class Segment(BaseModel):
    id: str
    title: str = ""
    concept_ids: list[str] = []
    panel_ids: list[str] = []


class Panel(BaseModel):
    id: Identifier
    scene: Text
    dialogue: list[Dialogue]
    image_url: str | None = None
    alt_text: Text
    concept_ids: list[Identifier] = Field(min_length=1)
    # Learning-science fields: all optional so older drafts and clients keep working.
    source: Source | None = None
    sources: list[Source] = []
    emphasis: list[str] = []
    role: Literal["pretraining", "teach", "summary"] | None = None


class Quiz(BaseModel):
    id: Identifier
    concept_id: Identifier
    question: Text
    options: list[Text] = Field(min_length=2, max_length=10)


class ValidationResult(BaseModel):
    status: Literal["passed", "failed", "not_run"]
    notes: list[str]


class Chapter(BaseModel):
    chapter_id: UUID
    document_id: UUID
    title: Text
    concepts: list[Concept] = Field(min_length=1)
    characters: list[Character] = Field(min_length=1)
    panels: list[Panel] = Field(min_length=1, max_length=6)
    quiz: Quiz
    segments: list[Segment] = []
    story_summary: str | None = None
    validation: ValidationResult
    generation_mode: Literal["live", "demo"]
    visual_mode: Literal["live", "cached", "placeholder"]


class AnswerResponse(BaseModel):
    correct: bool
    feedback: str
    mastery: dict[str, Literal[0, 1]]
    next_chapter: Chapter


class PrivatePanel(Panel):
    image_prompt: Text


class PrivateQuiz(Quiz):
    correct_index: Annotated[StrictInt, Field(ge=0)]
    explanation: Text

    @model_validator(mode="after")
    def answer_in_range(self):
        if self.correct_index >= len(self.options):
            raise ValueError("Quiz answer is outside the available options")
        return self


class Draft(BaseModel):
    title: Text
    characters: list[Character] = Field(min_length=1)
    panels: list[PrivatePanel] = Field(min_length=1, max_length=6)
    quiz: PrivateQuiz
    visual_style: str = "manhwa"
    segments: list[Segment] = []
    story_summary: str | None = None

    @model_validator(mode="after")
    def unique_ids(self):
        for collection in (self.panels, self.characters):
            ids = [item.id for item in collection]
            if len(ids) != len(set(ids)):
                raise ValueError("IDs must be unique within each collection")
        return self


def public_chapter(record: dict) -> Chapter:
    """Explicit allowlist: never serialize a private draft or PrivateQuiz to a client."""
    draft = record["draft"]
    return Chapter(
        chapter_id=record["id"], document_id=record["document_id"],
        title=draft["title"], concepts=[Concept(**c) for c in record["concepts"]],
        characters=[Character(**c) for c in draft["characters"]],
        panels=[Panel(
            id=p["id"], scene=p["scene"], dialogue=[Dialogue(**d) for d in p["dialogue"]],
            image_url=p.get("image_url"), alt_text=p["alt_text"], concept_ids=p["concept_ids"],
            source=p.get("source"), sources=p.get("sources") or [], emphasis=p.get("emphasis") or [],
            role=p.get("role"),
        ) for p in draft["panels"]],
        segments=draft.get("segments") or [], story_summary=draft.get("story_summary"),
        quiz=Quiz(id=draft["quiz"]["id"], concept_id=draft["quiz"]["concept_id"],
                  question=draft["quiz"]["question"], options=draft["quiz"]["options"]),
        validation=ValidationResult(**record["validation"]),
        generation_mode=record["generation_mode"], visual_mode=record["visual_mode"],
    )
