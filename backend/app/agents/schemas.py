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
    arc_beat: Literal['ki', 'sho', 'ten', 'ketsu']
    strip_id: str


class Strip(Strict):
    """One four-panel strip (yonkoma): panel_ids has exactly 4 entries, in ki, sho, ten, ketsu order."""
    id: str
    title: str
    concept_ids: List[str]
    panel_ids: List[str]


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


class Revision(Strict):
    """Replacement panels for the strips that failed validation: same ids, same order."""
    panels: List[Panel]


class Arc(Strict):
    """This lesson's place in the series: its module arc, what happens and the hook to the next lesson."""
    module_arc_title: str
    beat_summary: str
    hook: str
    planted_foreshadowing: List[str]
    resolved_foreshadowing: List[str]
    character_growth: List[str]


class Chapter(Strict):
    title: str
    characters: List[Character]
    panels: List[Panel]
    strips: List[Strip]
    story_summary: str
    arc: Arc
    quiz: Quiz


class Opening(Strict):
    """First strip only, so the learner can start reading while the rest is written."""
    title: str
    characters: List[Character]
    panels: List[Panel]
    strips: List[Strip]


class Remainder(Strict):
    """Everything after the opening strip: strips 2..N and the lesson-level fields."""
    panels: List[Panel]
    strips: List[Strip]
    story_summary: str
    arc: Arc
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


class ModuleArc(Strict):
    module_id: str
    arc_title: str
    summary: str
    conflict: str
    resolution: str


class CharacterArc(Strict):
    name: str
    role: str
    start: str
    growth: str
    end: str


class Foreshadow(Strict):
    id: str
    text: str
    pays_off_in_module: str


class Bible(Strict):
    """Series-level story plan, generated once per document."""
    logline: str
    protagonist_goal: str
    central_conflict: str
    climax: str
    modules: List[ModuleArc]
    character_arcs: List[CharacterArc]
    foreshadowing: List[Foreshadow]
