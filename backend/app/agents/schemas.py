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


class Knowledge(Strict):
    learning_objectives: List[str]
    concepts: List[Concept]


class Character(Strict):
    id: str
    name: str
    description: str


class Line(Strict):
    speaker: str
    text: str


class Panel(Strict):
    id: str
    scene: str
    image_prompt: str
    alt_text: str
    dialogue: List[Line]
    concept_ids: List[str]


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
    quiz: Quiz


class Issue(Strict):
    severity: Literal['error', 'warning']
    location: str
    message: str
    correction: str


class Review(Strict):
    issues: List[Issue]
    covered_concept_ids: List[str]
    answer_correct: bool


class Feedback(Strict):
    feedback: str
