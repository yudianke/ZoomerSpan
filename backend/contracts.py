from typing import Literal
from pydantic import BaseModel, Field


class Preferences(BaseModel):
    genre: Literal["Fantasy", "Science fiction", "Adventure", "Mystery", "Action", "Slice of life"] = "Fantasy"
    style: Literal["Colored manhwa", "Manga", "Educational comic"] = "Colored manhwa"
    level: Literal["Beginner", "Intermediate", "Advanced"] = "Beginner"
    depth: Literal["Quick overview", "Standard", "Comprehensive"] = "Standard"
    language: str = Field(default="English", min_length=1, max_length=40)
    panels: Literal[8, 10, 12] = 8
    accessibility: Literal["Standard", "Plain language", "Descriptive narration"] = "Standard"


class EpisodeRequest(BaseModel):
    document_id: str
    chapter: int = Field(ge=0)
    preferences: Preferences
    predecessor: str | None = None


class Concept(BaseModel):
    id: str
    name: str
    objective: str
    definition: str
    example: str
    formula_latex: str
    misconception: str
    prerequisites: list[str]
    related_concept_ids: list[str]
    pages: list[int]


class Knowledge(BaseModel):
    concepts: list[Concept]


class Character(BaseModel):
    name: str
    appearance: str
    personality: str
    motivation: str


class World(BaseModel):
    name: str
    setting: str
    rules: list[str]
    protagonist: Character
    supporting_cast: list[Character]
    conflict: str
    relationships: list[str]
    progression: list[str]


class PlotDecision(BaseModel):
    obstacle: str
    concept_ids: list[str]
    action: str
    consequence: str


class StoryDirection(World):
    opening_action: str
    immediate_goal: str
    personal_stakes: str
    world_rule_in_action: str
    initial_attempt: str
    reversal: str
    decisions: list[PlotDecision]
    payoff: str
    remaining_question: str


class Panel(BaseModel):
    number: int
    scene: str
    characters: list[str]
    expressions: str
    poses: str
    background: str
    camera: str
    dialogue: list[str]
    narration: str
    concept_ids: list[str]
    formula_latex: str
    diagram: str
    pages: list[int]
    image_prompt: str
    alt: str


class Question(BaseModel):
    kind: str
    prompt: str
    options: list[str]
    correct: int
    explanation: str
    concept_id: str
    pages: list[int]


class Flashcard(BaseModel):
    front: str
    back: str


class Storyboard(BaseModel):
    title: str
    synopsis: str
    panels: list[Panel]
    summary: list[str]
    flashcards: list[Flashcard]
    quiz: list[Question]
    continuity: str


class Audit(BaseModel):
    passed: bool
    issues: list[str]


class ReadingUpdate(BaseModel):
    panel: int | None = Field(default=None, ge=1)
    bookmark: int | None = Field(default=None, ge=1)


class QuizSubmission(BaseModel):
    answers: list[int]
