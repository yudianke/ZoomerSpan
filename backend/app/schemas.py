"""v1 public DTOs and separate private generation DTOs. No ORM objects cross the API."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")]
Text = Annotated[str, Field(min_length=1)]
# genre/difficulty reach the LLM prompt and cache keys: a short slug, never free text (prompt-injection and cache-flood guard).
SLUG_PATTERN = r"^[A-Za-z][A-Za-z0-9_-]{0,31}$"
Slug = Annotated[str, Field(pattern=SLUG_PATTERN)]
# output_language also reaches the prompt: "auto" or a BCP-47-like tag (zh-CN, en, pt-BR), never free text.
LANG_PATTERN = r"^(auto|[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3})$"
Lang = Annotated[str, Field(pattern=LANG_PATTERN)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Preferences(RequestModel):
    genre: Slug = "fantasy"
    difficulty: Slug = "beginner"
    regenerate: bool = False  # section generation only: ignore the cached chapter
    output_language: Lang = "en"  # "auto" = language of the source; else e.g. "zh-CN", "en"
    keep_terms_in_source_language: bool = True  # keep key terms in the source wording (for exams) inside translated text


class GenerateRequest(RequestModel):
    document_id: UUID
    genre: Slug = "fantasy"
    difficulty: Slug = "beginner"
    section_id: Identifier | None = None
    output_language: Lang = "en"
    keep_terms_in_source_language: bool = True


class AnswerRequest(RequestModel):
    chapter_id: UUID
    quiz_id: Identifier
    selected_index: Annotated[StrictInt, Field(ge=0)]
    user_id: Identifier | None = None  # optional, recorded in quiz_attempts (default "demo")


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
    figure_ids: list[str] = []  # source figures/tables the excerpt refers to (see GET /api/figures/{id})


class FigureOut(BaseModel):
    id: str
    page: int
    type: Literal["figure", "table", "chart", "diagram", "exhibit"]
    kind: Literal["raster", "vector", "caption_only"]
    label: str | None = None
    caption: str | None = None
    bbox: list[float]  # [x0, y0, x1, y1] as fractions (0..1) of the page, origin top-left
    width: int | None = None
    height: int | None = None
    url: str | None = None  # relative to the API origin; null for caption-only entries


class SectionOut(BaseModel):
    id: Identifier
    title: str
    level: int
    page_start: int
    page_end: int
    word_count: int
    figure_ids: list[str]
    part: int = 1
    parts: int = 1
    order: int = 0
    outline_level: int | None = None  # level in the PDF outline / heading hierarchy before Module-Lesson normalisation
    parent_id: str | None = None  # nearest enclosing section; level-1 sections are Modules, deeper ones Lessons
    module_id: str | None = None  # id of the level-1 ancestor (itself for a Module)
    kind: Literal["module", "lesson"] = "lesson"  # module = has child lessons
    generation: Literal["none", "generating", "ready", "error"] = "none"
    chapter_id: UUID | None = None
    job_id: str | None = None  # latest generate_section job, when one exists


class DocumentOut(BaseModel):
    id: UUID
    document_id: UUID
    title: str
    page_count: int
    processed_page_count: int
    truncated: bool
    status: Literal["ready"] = "ready"
    warnings: list[str] = []
    outline_source: str | None = None
    created_at: datetime | None = None
    cover_url: str | None = None  # GET /api/documents/{id}/cover; null = no real cover, keep the generated one
    cover_color: str | None = None  # "#rrggbb" main colour of the cover (placeholder/background); null until the cover was first rendered
    sections: list[SectionOut]
    figures: list[FigureOut]


class DocumentSummary(BaseModel):
    id: UUID
    title: str
    page_count: int
    created_at: datetime | None = None
    section_count: int
    cover_url: str | None = None
    cover_color: str | None = None
    archived_at: datetime | None = None


class RenameBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class BlockOut(BaseModel):
    type: Literal["heading", "paragraph", "caption"]
    text: str
    bbox: list[float]
    level: int | None = None
    figure_id: str | None = None


class ReferenceOut(BaseModel):
    text: str
    label: str
    target_figure_id: str | None = None
    context: str = ""


class PageOut(BaseModel):
    page: int
    width: float | None = None  # PDF points
    height: float | None = None
    image_url: str | None = None
    text_quality: float | None = None  # 0..1; low values (garbled or no text layer) are OCR candidates
    blocks: list[BlockOut]
    figures: list[FigureOut]
    references: list[ReferenceOut]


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


class Arc(BaseModel):
    """Where this lesson sits in the series story (module arc, what happened, the hook to the next lesson)."""
    module_arc_title: str = ""
    beat_summary: str = ""
    hook: str = ""
    planted_foreshadowing: list[str] = []
    resolved_foreshadowing: list[str] = []
    character_growth: list[str] = []


class Strip(BaseModel):
    """One four-panel strip (yonkoma): exactly 4 panel ids in ki, sho, ten, ketsu order."""
    id: str
    title: str = ""
    concept_ids: list[str] = []
    panel_ids: list[str] = []


class StoryModule(BaseModel):
    module_id: str
    arc_title: str = ""
    summary: str = ""
    started: bool = False


class StoryCharacter(BaseModel):
    name: str
    role: str = ""
    start: str = ""
    latest_growth: str = ""


class StoryOut(BaseModel):
    """GET /api/documents/{id}/story: public part of the story bible (no climax or foreshadowing)."""
    status: Literal["none", "ready"]
    logline: str = ""
    protagonist_goal: str = ""
    central_conflict: str = ""
    modules: list[StoryModule] = []
    characters: list[StoryCharacter] = []


class Panel(BaseModel):
    id: Identifier
    scene: Text
    dialogue: list[Dialogue]
    image_url: str | None = None
    visual_mode: Literal["live", "cached", "placeholder"] | None = None  # how this panel's art was made
    alt_text: Text
    concept_ids: list[Identifier] = Field(min_length=1)
    # Learning-science fields: all optional so older drafts and clients keep working.
    source: Source | None = None
    sources: list[Source] = []
    emphasis: list[str] = []
    role: Literal["pretraining", "teach", "summary"] | None = None
    arc_beat: Literal["ki", "sho", "ten", "ketsu"] | None = None
    beat: Literal["ki", "sho", "ten", "ketsu"] | None = None  # same as arc_beat
    strip_id: str | None = None
    quote_only: bool = False  # dialogue could not be verified twice: the panel shows only the textbook quote
    issues: list[str] = []  # unresolved validation notes for this panel


class Quiz(BaseModel):
    id: Identifier
    concept_id: Identifier
    question: Text
    options: list[Text] = Field(min_length=2, max_length=10)


class ValidationResult(BaseModel):
    status: Literal["passed", "warnings", "failed", "not_run"]  # warnings: published with unresolved checks
    notes: list[str]


class Chapter(BaseModel):
    chapter_id: UUID
    document_id: UUID
    title: Text
    concepts: list[Concept] = Field(min_length=1)
    characters: list[Character] = Field(min_length=1)
    panels: list[Panel] = Field(min_length=1, max_length=16)
    quiz: Quiz
    segments: list[Segment] = []
    strips: list[Strip] = []
    story_summary: str | None = None
    arc: Arc | None = None
    validation: ValidationResult
    generation_mode: Literal["live", "demo"]
    visual_mode: Literal["live", "cached", "placeholder", "partial"]  # partial: some panels are sketches
    section_id: str | None = None
    source_pages: list[int] = []
    figures: list[FigureOut] = []  # figures referenced by the concepts, in concept order


class AnswerResponse(BaseModel):
    correct: bool
    feedback: str
    mastery: dict[str, Literal[0, 1]]
    next_chapter: Chapter
    # Added for the quiz overhaul (all optional, old clients ignore them):
    concept_id: str | None = None
    explanation: str | None = None
    source_page: int | None = None
    section_id: str | None = None
    source_excerpt: str | None = None
    panel_id: str | None = None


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
    panels: list[PrivatePanel] = Field(min_length=1, max_length=16)
    quiz: PrivateQuiz
    visual_style: str = "manhwa"
    segments: list[Segment] = []
    strips: list[Strip] = []
    story_summary: str | None = None
    arc: Arc | None = None

    @model_validator(mode="after")
    def unique_ids(self):
        for collection in (self.panels, self.characters):
            ids = [item.id for item in collection]
            if len(ids) != len(set(ids)):
                raise ValueError("IDs must be unique within each collection")
        return self


def figure_out(figure: dict) -> FigureOut:
    w, h = figure.get("page_width") or 1, figure.get("page_height") or 1
    x0, y0, x1, y1 = figure["bbox"]
    has_image = figure["kind"] != "caption_only"
    return FigureOut(id=figure["id"], page=figure["page"], type=figure["type"], kind=figure["kind"], label=figure.get("label"),
                     caption=figure.get("caption"), bbox=[round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
                     width=figure.get("width"), height=figure.get("height"),
                     url=f"/api/figures/{figure['id']}" if has_image else None)


def public_chapter(record: dict, figures: dict | None = None) -> Chapter:
    """Explicit allowlist: never serialize a private draft or PrivateQuiz to a client.

    `figures` maps figure id -> stored figure dict of the chapter's document."""
    draft = record["draft"]
    figures = figures or {}
    ids = list(dict.fromkeys(f for c in record["concepts"] for f in c.get("figure_ids", []) if f in figures))
    return Chapter(
        section_id=record.get("section_id"), source_pages=sorted({c["source_page"] for c in record["concepts"]}),
        figures=[figure_out(figures[f]) for f in ids],
        chapter_id=record["id"], document_id=record["document_id"],
        title=draft["title"], concepts=[Concept(**c) for c in record["concepts"]],
        characters=[Character(**c) for c in draft["characters"]],
        panels=[Panel(
            id=p["id"], scene=p["scene"], dialogue=[Dialogue(**d) for d in p["dialogue"]],
            image_url=p.get("image_url"), visual_mode=p.get("visual_mode"), alt_text=p["alt_text"], concept_ids=p["concept_ids"],
            source=p.get("source"), sources=p.get("sources") or [], emphasis=p.get("emphasis") or [],
            role=p.get("role"), arc_beat=p.get("arc_beat"), beat=p.get("beat"), strip_id=p.get("strip_id"),
            quote_only=bool(p.get("quote_only")), issues=p.get("issues") or [],
        ) for p in draft["panels"]],
        segments=draft.get("segments") or [], strips=draft.get("strips") or [], story_summary=draft.get("story_summary"), arc=draft.get("arc"),
        quiz=Quiz(id=draft["quiz"]["id"], concept_id=draft["quiz"]["concept_id"],
                  question=draft["quiz"]["question"], options=draft["quiz"]["options"]),
        validation=ValidationResult(**record["validation"]),
        generation_mode=record["generation_mode"], visual_mode=record["visual_mode"],
    )


class SectionGenerateResponse(BaseModel):
    status: str  # "ready" (chapter included) or the job status: queued | running | retrying | ...
    job_id: str | None = None
    chapter: Chapter | None = None


class LocateResponse(BaseModel):
    page: int
    method: Literal["exact", "normalized", "windows", "block", "fuzzy"]
    width: float | None = None  # page size in PDF points
    height: float | None = None
    bboxes: list[list[float]]  # fractions (0..1) of the page, origin top-left: same unit as pages/{n} blocks
    bboxes_pt: list[list[float]]  # the same boxes in PDF points, origin top-left
