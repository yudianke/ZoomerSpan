"""Model output shapes. No defaults and no extras, so the JSON schema is strict-compatible."""
from typing import List, Literal
from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Concept(Strict):
    id: str
    name: str
    explanation: str
    definitions: List[str]
    formulas: List[str]
    examples: List[str]
    source_page: int
    source_excerpt: str
    learning_objective: str


class Knowledge(Strict):
    concepts: List[Concept]


class Character(Strict):
    id: str
    name: str
    description: str


class Line(Strict):
    speaker: str
    text: str


class Source(Strict):
    """Where in the textbook a panel's teaching comes from (the reader's "view source" link)."""
    page: int
    section_id: str
    paragraph_id: str
    quote: str


class Panel(Strict):
    id: str
    scene: str
    image_prompt: str
    alt_text: str
    dialogue: List[Line]
    concept_ids: List[str]
    source: Source
    sources: List[Source]
    emphasis: List[str]
    role: Literal['pretraining', 'teach', 'summary']


class Segment(Strict):
    id: str
    title: str
    concept_ids: List[str]
    panel_ids: List[str]


class Quiz(Strict):
    id: str
    concept_id: str
    question: str
    options: List[str]
    correct_index: int
    explanation: str


class Chapter(Strict):
    title: str
    characters: List[Character]
    panels: List[Panel]
    segments: List[Segment]
    story_summary: str
    quiz: Quiz


class PanelCheck(Strict):
    panel_id: str
    support: Literal['supported', 'partial', 'unsupported']
    unsupported_claims: List[str]
    decorative: bool
    correction: str


class Issue(Strict):
    severity: Literal['error', 'warning']
    location: str
    message: str
    correction: str


class Review(Strict):
    issues: List[Issue]
    covered_concept_ids: List[str]
    answer_correct: bool
    panel_checks: List[PanelCheck]


class Feedback(Strict):
    feedback: str
