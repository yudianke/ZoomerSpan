"""FSRS scheduling (py-fsrs, MIT). Daily review app: no intra-day learning steps, so every answer schedules
the card for a later day and nothing comes back in the same session."""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler, State

log = logging.getLogger("app.review")
GRADES = {"again": 1, "hard": 2, "good": 3, "easy": 4}
GRADE_NAMES = {v: k for k, v in GRADES.items()}
DESIRED_RETENTION = 0.9
_scheduler = Scheduler(desired_retention=DESIRED_RETENTION, learning_steps=(), relearning_steps=(), enable_fuzzing=False)


def parse_grade(value) -> int:
    """Accepts 1-4 or 'again'/'hard'/'good'/'easy'. Raises ValueError otherwise."""
    if isinstance(value, bool):
        raise ValueError("grade must be 1-4 or again/hard/good/easy")
    if isinstance(value, str):
        key = value.strip().lower()
        if key in GRADES:
            return GRADES[key]
        if key.isdigit():
            value = int(key)
    if isinstance(value, int) and 1 <= value <= 4:
        return value
    raise ValueError("grade must be 1-4 or again/hard/good/easy")


def aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


@dataclass
class Memory:
    state: int
    step: int | None
    stability: float | None
    difficulty: float | None
    due: datetime
    last_review: datetime | None

    def card(self) -> Card:
        return Card(state=State(self.state), step=self.step, stability=self.stability, difficulty=self.difficulty,
                    due=aware(self.due), last_review=aware(self.last_review))


def new_memory(now: datetime) -> Memory:
    """A fresh card is due immediately."""
    return Memory(state=State.Learning.value, step=None, stability=None, difficulty=None, due=now, last_review=None)


def review(memory: Memory, grade: int, now: datetime) -> Memory:
    card, _ = _scheduler.review_card(memory.card(), Rating(grade), now)
    return Memory(state=card.state.value, step=card.step, stability=card.stability, difficulty=card.difficulty,
                  due=card.due, last_review=card.last_review)


def retrievability(memory: Memory, now: datetime) -> float | None:
    if memory.last_review is None or memory.stability is None:
        return None
    return float(_scheduler.get_card_retrievability(memory.card(), now))
