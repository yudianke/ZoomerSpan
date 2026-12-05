"""Pure rules: XP, levels, streaks with freezes, concept mastery, badges, unlocking. No I/O."""
import math
from datetime import date

# ---- tunables (also exposed per document through ProgressConfig) -----------------------------------
DEFAULT_CONFIG = {
    "sequential": True,          # lessons inside a module unlock in order
    "module_prereqs": {},        # {module_id: [module_id, ...]}; absent -> previous module (when sequential)
    "read_threshold": 90,        # read_pct (0-100) that counts as "finished reading"
    "pass_score": 70,            # quiz_score (0-100) that counts as passed when quiz_passed is not sent (default follows QUIZ_PASS_THRESHOLD)
    "deadline": None,            # "YYYY-MM-DD", reminder only; never penalises
    "deadline_reminders": True,
    "daily_goal_sections": 1,    # separate from the streak, which only needs one finished section
}


def default_config() -> dict:
    """DEFAULT_CONFIG with pass_score taken from the shared QUIZ_PASS_THRESHOLD (read at call time)."""
    from app.config import quiz_pass_threshold
    return {**DEFAULT_CONFIG, "pass_score": round(quiz_pass_threshold() * 100)}


XP = {"read": 10, "quiz_passed": 20, "first_perfect": 15, "module": 30, "combo_step": 5, "combo_cap": 5}
FREEZE_CAP, FREEZE_START = 2, 1
MASTERY_LEVELS = ("attempted", "familiar", "proficient", "mastered")
PROFICIENT_PLUS = {"proficient", "mastered"}


def xp_for_level(level: int) -> int:
    """Total XP needed to reach `level` (level 1 = 0 XP, 2 = 100, 3 = 300, 4 = 600 ...)."""
    return 50 * level * (level - 1)


def level_for_xp(xp: int) -> int:
    level = 1
    while xp >= xp_for_level(level + 1):
        level += 1
    return level


def level_info(xp: int) -> dict:
    level = level_for_xp(xp)
    floor, ceiling = xp_for_level(level), xp_for_level(level + 1)
    return {"xp": xp, "level": level, "xp_into_level": xp - floor, "xp_for_next": ceiling - floor}


def combo_bonus(combo: int) -> int:
    """Bonus for the n-th correct formal quiz in a row (n >= 2). Rewards correctness, never click counts."""
    return 0 if combo < 2 else min(combo - 1, XP["combo_cap"]) * XP["combo_step"]


# ---- streak with freezes --------------------------------------------------------------------------
def iso_week(day: date) -> tuple[int, int]:
    year, week, _ = day.isocalendar()
    return year, week


def refill_freezes(freezes: int, freeze_week: str | None, today: date) -> tuple[int, str]:
    """One freeze per ISO week, capped. Returns (freezes, week_key)."""
    key = "%d-%02d" % iso_week(today)
    if freeze_week is None:
        return freezes, key
    return (min(FREEZE_CAP, freezes + 1) if key != freeze_week else freezes), key


def streak_view(streak: int, last_active: date | None, freezes: int, today: date) -> dict:
    """Read-only view: what the learner sees today. Copy stays encouraging, never blaming."""
    if streak <= 0 or last_active is None:
        return {"streak_days": 0, "status": "new", "freezes": freezes}
    missed = (today - last_active).days - 1
    if missed < 0 or missed == 0:
        status = "active" if last_active == today else "at_risk"  # at_risk: one lesson today keeps it going
        return {"streak_days": streak, "status": status, "freezes": freezes}
    if missed <= freezes:
        return {"streak_days": streak, "status": "freeze_ready", "freezes": freezes}  # freezes cover the gap
    return {"streak_days": 0, "status": "restart", "freezes": freezes}


def advance_streak(streak: int, last_active: date | None, freezes: int, today: date) -> tuple[int, int, int]:
    """Called when a lesson is finished. Returns (streak, freezes_left, freezes_used)."""
    if last_active == today:
        return max(streak, 1), freezes, 0
    if last_active is None or streak <= 0:
        return 1, freezes, 0
    missed = (today - last_active).days - 1
    if missed <= 0:
        return streak + 1, freezes, 0
    if missed <= freezes:
        return streak + 1, freezes - missed, missed
    return 1, freezes, 0


# ---- concept mastery (can go up and down) ---------------------------------------------------------
WINDOW = 5


def mastery_level(recent: list[bool]) -> str:
    n, c = len(recent), sum(recent)
    if n >= 4 and c / n >= 0.8:
        return "mastered"
    if n >= 2 and c >= 2 and c / n >= 0.66:
        return "proficient"
    if c >= 1:
        return "familiar"
    return "attempted"


# ---- badges: data-driven --------------------------------------------------------------------------
# rule = (stat, minimum). Stats come from `badge_stats()`; add a badge by adding a row.
BADGES = [
    {"id": "first_lesson", "title": "First Steps", "description": "Finish your first lesson.", "icon": "seedling", "rule": ("sections_completed", 1)},
    {"id": "five_lessons", "title": "On a Roll", "description": "Finish 5 lessons.", "icon": "rocket", "rule": ("sections_completed", 5)},
    {"id": "first_module", "title": "Module Cleared", "description": "Clear a whole module.", "icon": "flag", "rule": ("modules_completed", 1)},
    {"id": "sharp_mind", "title": "Sharp Mind", "description": "Get a perfect score on a quiz.", "icon": "bullseye", "rule": ("perfect_quizzes", 1)},
    {"id": "combo_3", "title": "Combo x3", "description": "Pass 3 quizzes in a row.", "icon": "bolt", "rule": ("best_combo", 3)},
    {"id": "streak_3", "title": "3-Day Streak", "description": "Learn 3 days in a row.", "icon": "flame", "rule": ("longest_streak", 3)},
    {"id": "streak_7", "title": "Week Warrior", "description": "Learn 7 days in a row.", "icon": "flame", "rule": ("longest_streak", 7)},
    {"id": "proficient_3", "title": "Getting It", "description": "Reach Proficient on 3 concepts.", "icon": "brain", "rule": ("concepts_proficient", 3)},
    {"id": "mastered_1", "title": "Concept Master", "description": "Master a concept.", "icon": "crown", "rule": ("concepts_mastered", 1)},
    {"id": "xp_500", "title": "500 XP", "description": "Earn 500 XP.", "icon": "star", "rule": ("xp", 500)},
]


def earned_badges(stats: dict, already: set[str]) -> list[dict]:
    return [b for b in BADGES if b["id"] not in already and stats.get(b["rule"][0], 0) >= b["rule"][1]]


def public_badge(badge: dict, awarded_at: str | None = None) -> dict:
    out = {k: badge[k] for k in ("id", "title", "description", "icon")}
    if awarded_at:
        out["awarded_at"] = awarded_at
    return out


# ---- unlocking ------------------------------------------------------------------------------------
def compute_availability(modules: list[dict], completed: set[str], mode: str, config: dict) -> dict[str, str | None]:
    """sid -> None when open, else a human-readable unlock condition. Free mode opens everything."""
    if mode != "mandatory":
        return {s["id"]: None for m in modules for s in m["sections"]}
    by_id = {m["id"]: m for m in modules}
    prereqs = config.get("module_prereqs") or {}
    module_done = {m["id"]: all(s["id"] in completed for s in m["sections"]) for m in modules}
    out: dict[str, str | None] = {}
    for index, module in enumerate(modules):
        if module["id"] in prereqs:
            needed = [p for p in prereqs[module["id"]] if p in by_id]
        else:
            needed = [modules[index - 1]["id"]] if index and config.get("sequential", True) else []
        blocker = next((p for p in needed if not module_done[p]), None)
        for position, section in enumerate(module["sections"]):
            if blocker:
                out[section["id"]] = f"Complete the module \"{by_id[blocker]['title']}\" first."
                continue
            earlier = next((s for s in module["sections"][:position] if s["id"] not in completed), None) if config.get("sequential", True) else None
            out[section["id"]] = f"Finish \"{earlier['title']}\" and pass its quiz first." if earlier else None
    return out
