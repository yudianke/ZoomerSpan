"""Progress service: all reads/writes of progress_* tables. Synchronous; call from FastAPI sync routes."""
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from ..services.errors import ServiceError
from . import rules
from .models import (BadgeAward, Base, ConceptState, DocConfig, DocState, Learner, ModuleState,
                     SectionState, XpEvent)
from .structure import build_structure

log = logging.getLogger("app.progress")
MODES = ("free", "mandatory")
_TABLES = [m.__table__ for m in (Learner, DocState, SectionState, ConceptState, ModuleState, BadgeAward, XpEvent, DocConfig)]


def utcnow() -> datetime:  # patched in tests
    return datetime.now(timezone.utc)


def today_for(tz: str | None, now: datetime) -> date:
    try:
        return now.astimezone(ZoneInfo(tz)).date() if tz else now.date()
    except Exception:
        return now.date()


def _aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


class ProgressService:
    def __init__(self, database):
        self.db = database
        Base.metadata.create_all(database.engine, tables=_TABLES)  # idempotent, safe next to Database.initialize

    # ---------------- structure / config ----------------
    def _structure(self, document_id: str) -> list[dict]:
        return build_structure(self.db.document(document_id))

    def _config(self, session, document_id: str) -> dict:
        row = session.get(DocConfig, document_id)
        return {**rules.default_config(), **(row.config if row else {})}

    def set_config(self, document_id: str, patch: dict) -> dict:
        structure = self._structure(document_id)
        known = {m["id"] for m in structure}
        for key in patch.get("module_prereqs") or {}:
            if key not in known:
                raise ServiceError(422, f"Unknown module id: {key}")
        with self.db.sessions.begin() as s:
            row = s.get(DocConfig, document_id) or DocConfig(document_id=document_id, config={})
            row.config = {**row.config, **patch}
            s.add(row)
            s.flush()
            log.info("progress_config document=%s keys=%s", document_id, sorted(patch))
            return {**rules.default_config(), **row.config}

    def config(self, document_id: str) -> dict:
        self._structure(document_id)
        with self.db.sessions() as s:
            return self._config(s, document_id)

    # ---------------- learner ----------------
    def _learner(self, s, learner_id: str, now: datetime, today: date) -> Learner:
        row = s.get(Learner, learner_id)
        if row is None:
            row = Learner(learner_id=learner_id, created_at=now, freezes=rules.FREEZE_START,
                          freeze_week="%d-%02d" % rules.iso_week(today))
            s.add(row)
            s.flush()
            log.info("progress_learner_created learner=%s", learner_id)
        row.freezes, row.freeze_week = rules.refill_freezes(row.freezes, row.freeze_week, today)
        return row

    def _doc_state(self, s, learner_id, document_id, now) -> DocState:
        row = s.get(DocState, (learner_id, document_id))
        if row is None:
            row = DocState(learner_id=learner_id, document_id=document_id, mode="free", mode_chosen=False,
                           started_at=now, updated_at=now)
            s.add(row)
            s.flush()
        return row

    def _sections(self, s, learner_id, document_id) -> dict[str, SectionState]:
        rows = s.scalars(select(SectionState).where(SectionState.learner_id == learner_id,
                                                    SectionState.document_id == document_id))
        return {r.section_id: r for r in rows}

    # ---------------- views ----------------
    @staticmethod
    def _status(row, locked_reason, mode) -> str:
        if row is not None and row.completed:
            return "completed"
        if mode == "mandatory" and locked_reason:
            return "locked"
        if row is not None and (row.read_pct > 0 or row.attempts > 0):
            return "in_progress"
        return "available"

    def _section_view(self, row, status, hint) -> dict:
        return {"status": status, "read_pct": round(row.read_pct, 1) if row else 0,
                "quiz_passed": bool(row and row.quiz_passed),
                "best_score": row.best_score if row else None,
                "attempts": row.attempts if row else 0, "practice_attempts": row.practice_attempts if row else 0,
                "unlock_hint": hint if status == "locked" else None}

    def progress(self, learner_id: str, document_id: str, tz: str | None = None) -> dict:
        structure = self._structure(document_id)
        now = utcnow()
        today = today_for(tz, now)
        with self.db.sessions.begin() as s:
            learner = self._learner(s, learner_id, now, today)
            doc = s.get(DocState, (learner_id, document_id))
            mode = doc.mode if doc else "free"
            config = self._config(s, document_id)
            rows = self._sections(s, learner_id, document_id)
            completed = {sid for sid, r in rows.items() if r.completed}
            hints = rules.compute_availability(structure, completed, mode, config)
            sections = {sec["id"]: self._section_view(rows.get(sec["id"]), self._status(rows.get(sec["id"]), hints[sec["id"]], mode), hints[sec["id"]])
                        for m in structure for sec in m["sections"]}
            modules = [{"id": m["id"], "title": m["title"], "total": len(m["sections"]),
                        "completed": sum(sec["id"] in completed for sec in m["sections"])} for m in structure]
            total = sum(m["total"] for m in modules)
            done = sum(m["completed"] for m in modules)
            badges = self._badges(s, learner_id)
            concepts = self._concept_summary(s, learner_id, document_id)
            streak = rules.streak_view(learner.streak_days, learner.last_active, learner.freezes, today)
            daily_done = self._completed_today(s, learner_id, today, tz)
            return {
                "mode": mode, "mode_chosen": bool(doc and doc.mode_chosen),
                **rules.level_info(learner.xp),
                "streak_days": streak["streak_days"], "streak": streak,
                "daily_goal": {"target": config["daily_goal_sections"], "done": daily_done},
                "modules": modules, "sections": sections, "badges": badges,
                "overall": {"completed": done, "total": total, "percent": round(100 * done / total) if total else 0},
                "current_section_id": self._continue_target(structure, sections, doc),
                "concepts": concepts, "deadline": self._deadline(config, today),
                "config": {k: config[k] for k in ("sequential", "read_threshold", "pass_score")},
            }

    @staticmethod
    def _deadline(config, today) -> dict | None:
        if not config.get("deadline"):
            return None
        try:
            days = (date.fromisoformat(config["deadline"]) - today).days
        except ValueError:
            return None
        return {"date": config["deadline"], "days_left": days, "reminders": bool(config.get("deadline_reminders", True))}

    @staticmethod
    def _continue_target(structure, sections, doc) -> str | None:
        """Last touched lesson if still open, else the first unfinished open lesson."""
        if doc and doc.last_section_id and sections.get(doc.last_section_id, {}).get("status") in ("in_progress", "available"):
            return doc.last_section_id
        for module in structure:
            for sec in module["sections"]:
                if sections[sec["id"]]["status"] in ("in_progress", "available"):
                    return sec["id"]
        return None

    def _completed_today(self, s, learner_id, today, tz) -> int:
        start = datetime.combine(today, datetime.min.time(), tzinfo=ZoneInfo(tz) if tz else timezone.utc)
        try:
            rows = s.scalars(select(SectionState.completed_at).where(
                SectionState.learner_id == learner_id, SectionState.completed_at >= start.astimezone(timezone.utc).replace(tzinfo=None) - timedelta(seconds=0)))
            return sum(1 for r in rows if r is not None and _aware(r) >= start)
        except Exception:  # never let a stats counter break the main response
            return 0

    def _badges(self, s, learner_id) -> list[dict]:
        by_id = {b["id"]: b for b in rules.BADGES}
        rows = s.scalars(select(BadgeAward).where(BadgeAward.learner_id == learner_id).order_by(BadgeAward.awarded_at))
        return [rules.public_badge(by_id[r.badge_id], _aware(r.awarded_at).isoformat()) for r in rows if r.badge_id in by_id]

    def _concept_summary(self, s, learner_id, document_id) -> list[dict]:
        rows = s.scalars(select(ConceptState).where(ConceptState.learner_id == learner_id, ConceptState.document_id == document_id))
        return [{"concept": r.concept, "level": r.level} for r in rows]

    # ---------------- mode ----------------
    def set_mode(self, learner_id: str, document_id: str, mode: str, tz: str | None = None) -> dict:
        if mode not in MODES:
            raise ServiceError(422, "mode must be 'free' or 'mandatory'.")
        self._structure(document_id)
        now = utcnow()
        with self.db.sessions.begin() as s:
            self._learner(s, learner_id, now, today_for(tz, now))
            doc = self._doc_state(s, learner_id, document_id, now)
            log.info("progress_mode learner=%s document=%s %s->%s", learner_id, document_id, doc.mode, mode)
            doc.mode, doc.mode_chosen, doc.updated_at = mode, True, now  # completed rows are never touched
        return self.progress(learner_id, document_id, tz)

    # ---------------- recording ----------------
    def record(self, learner_id: str, document_id: str, section_id: str, body: dict, tz: str | None = None) -> dict:
        structure = self._structure(document_id)
        module = next((m for m in structure if any(x["id"] == section_id for x in m["sections"])), None)
        if module is None:
            raise ServiceError(404, "Section not found.")
        now = utcnow()
        today = today_for(tz, now)
        with self.db.sessions.begin() as s:
            learner = self._learner(s, learner_id, now, today)
            level_before = rules.level_for_xp(learner.xp)
            doc = self._doc_state(s, learner_id, document_id, now)
            config = self._config(s, document_id)
            rows = self._sections(s, learner_id, document_id)
            before_completed = {sid for sid, r in rows.items() if r.completed}
            before = rules.compute_availability(structure, before_completed, doc.mode, config)
            if doc.mode == "mandatory" and before.get(section_id) and section_id not in before_completed:
                log.info("progress_blocked learner=%s section=%s hint=%s", learner_id, section_id, before[section_id])
                raise ServiceError(409, before[section_id])
            row = rows.get(section_id)
            if row is None:
                row = SectionState(learner_id=learner_id, document_id=document_id, section_id=section_id, started_at=now, has_quiz=True,
                                    quiz_passed=False, completed=False, read_awarded=False, quiz_awarded=False, perfect_awarded=False, concepts=[])
                s.add(row)
                rows[section_id] = row
            for name in ("read_pct", "attempts", "practice_attempts", "time_spent_sec", "xp_earned"):
                if getattr(row, name) is None:
                    setattr(row, name, 0)
            gains: list[dict] = []

            def award(kind: str, xp: int):
                if xp > 0:
                    gains.append({"kind": kind, "xp": xp})
                    row.xp_earned += xp
                    s.add(XpEvent(learner_id=learner_id, document_id=document_id, section_id=section_id, kind=kind, xp=xp, created_at=now))

            threshold, pass_score = config["read_threshold"], config["pass_score"]
            if body.get("read_pct") is not None:
                row.read_pct = max(row.read_pct, min(100.0, float(body["read_pct"])))
            if body.get("has_quiz") is not None:
                row.has_quiz = bool(body["has_quiz"])
            if body.get("time_spent_sec"):
                row.time_spent_sec += max(0, min(int(body["time_spent_sec"]), 3600))
            concept_results = self._concepts(body.get("concepts"))
            has_quiz_result = body.get("quiz_score") is not None or body.get("quiz_passed") is not None
            if has_quiz_result and body.get("quiz_kind", "final") == "practice":
                row.practice_attempts += 1  # practice is never scored and earns nothing
            elif has_quiz_result:
                score = body.get("quiz_score")
                passed = body.get("quiz_passed")
                if passed is None:
                    passed = score is not None and score >= pass_score
                row.attempts += 1
                if score is not None:
                    row.best_score = max(row.best_score or 0, float(score))
                if passed:
                    row.quiz_passed = True
                    if not row.quiz_awarded:
                        row.quiz_awarded = True
                        learner.combo += 1
                        learner.best_combo = max(learner.best_combo, learner.combo)
                        learner.quizzes_passed += 1
                        award("quiz_passed", rules.XP["quiz_passed"])
                        award("combo", rules.combo_bonus(learner.combo))
                else:
                    learner.combo = 0
                if score is not None and score >= 100 and not row.perfect_awarded:
                    row.perfect_awarded = True
                    learner.perfect_quizzes += 1
                    award("first_perfect", rules.XP["first_perfect"])
                self._update_concepts(s, learner_id, document_id, row, concept_results, bool(passed))
            if row.read_pct >= threshold and not row.read_awarded:
                row.read_awarded = True
                award("read", rules.XP["read"])
            newly_completed = False
            if not row.completed:
                read_ok = row.read_pct >= threshold
                quiz_ok = row.quiz_passed or not row.has_quiz or doc.mode != "mandatory"
                if read_ok and quiz_ok:
                    row.completed, row.completed_at, newly_completed = True, now, True
                    learner.sections_completed += 1
                    if not row.time_spent_sec:
                        row.time_spent_sec = int(min((now - _aware(row.started_at)).total_seconds(), 1800))
            doc.last_section_id, doc.updated_at = section_id, now
            # streak: a finished lesson keeps it alive; freezes cover missed days automatically
            freeze_used = 0
            if newly_completed:
                learner.streak_days, learner.freezes, freeze_used = rules.advance_streak(learner.streak_days, learner.last_active, learner.freezes, today)
                learner.last_active = today
                learner.longest_streak = max(learner.longest_streak, learner.streak_days)
            module_result = None
            completed_now = before_completed | ({section_id} if newly_completed else set())
            if newly_completed and all(x["id"] in completed_now for x in module["sections"]) and s.get(ModuleState, (learner_id, document_id, module["id"])) is None:
                award("module", rules.XP["module"])
                learner.modules_completed += 1
                module_result = self._module_result(s, learner_id, document_id, module, rows, now)
                s.add(ModuleState(learner_id=learner_id, document_id=document_id, module_id=module["id"], completed_at=now, result=module_result))
            total_gain = sum(g["xp"] for g in gains)
            learner.xp += total_gain
            s.flush()
            new_badges = self._grant_badges(s, learner, document_id, now)
            after = rules.compute_availability(structure, completed_now, doc.mode, config)
            unlocked = [sid for sid, hint in before.items() if hint and not after[sid] and sid not in completed_now]
            level_after = rules.level_for_xp(learner.xp)
            view = self._section_view(row, self._status(row, after[section_id], doc.mode), after[section_id])
            log.info("progress_record learner=%s doc=%s section=%s mode=%s read=%.0f gains=%s completed=%s unlocked=%s badges=%s module=%s",
                     learner_id, document_id, section_id, doc.mode, row.read_pct, gains, newly_completed, unlocked,
                     [b["id"] for b in new_badges], module_result is not None)
            return {"section": {"id": section_id, **view, "completed": row.completed}, "unlocked": unlocked,
                    "xp_gained": total_gain, "xp_breakdown": gains, "level_up": level_after > level_before,
                    "level": level_after, "xp": learner.xp, "badges": new_badges,
                    "streak_days": learner.streak_days, "freeze_used": freeze_used,
                    "module_result": module_result}

    # ---------------- concepts ----------------
    @staticmethod
    def _concepts(raw) -> list[tuple[str, bool | None]]:
        """Accept ["name", ...] or [{"id"|"concept": name, "correct": bool}, ...]."""
        out = []
        for item in raw or []:
            if isinstance(item, str):
                out.append((item[:120], None))
            elif isinstance(item, dict):
                name = item.get("id") or item.get("concept") or item.get("name")
                if name:
                    out.append((str(name)[:120], item.get("correct")))
        return out

    def _update_concepts(self, s, learner_id, document_id, row, results, passed: bool):
        names = list(row.concepts or [])
        for name, correct in results:
            ok = passed if correct is None else bool(correct)
            state = s.get(ConceptState, (learner_id, document_id, name))
            if state is None:
                state = ConceptState(learner_id=learner_id, document_id=document_id, concept=name, recent=[])
                s.add(state)
            state.recent = (list(state.recent or []) + [ok])[-rules.WINDOW:]
            state.level = rules.mastery_level(state.recent)  # recomputed, so it can go down as well as up
            if name not in names:
                names.append(name)
        row.concepts = names

    def _module_result(self, s, learner_id, document_id, module, rows, now) -> dict:
        ids = [x["id"] for x in module["sections"]]
        sec_rows = [rows[i] for i in ids if i in rows]
        scored = [r.best_score for r in sec_rows if r.best_score is not None]
        names = sorted({c for r in sec_rows for c in (r.concepts or [])})
        levels = {c.concept: c.level for c in s.scalars(select(ConceptState).where(
            ConceptState.learner_id == learner_id, ConceptState.document_id == document_id, ConceptState.concept.in_(names)))} if names else {}
        proficient = sum(1 for n in names if levels.get(n) in rules.PROFICIENT_PLUS)
        score = round(sum(scored) / len(scored)) if scored else None
        stars = 3 if score is None or score >= 90 else 2 if score >= 70 else 1
        return {"module_id": module["id"], "title": module["title"], "score": score, "stars": stars,
                "time_spent_sec": sum(r.time_spent_sec for r in sec_rows),
                "concepts": [{"concept": n, "level": levels.get(n, "attempted")} for n in names],
                "concepts_proficient": proficient, "concepts_total": len(names),
                "xp_gained": sum(r.xp_earned for r in sec_rows) , "lessons": len(ids),
                "completed_at": now.isoformat()}

    def module_result(self, learner_id: str, document_id: str, module_id: str) -> dict:
        self._structure(document_id)
        with self.db.sessions() as s:
            row = s.get(ModuleState, (learner_id, document_id, module_id))
            if row is None:
                raise ServiceError(404, "Module not completed yet.")
            return row.result

    # ---------------- badges & stats ----------------
    def _badge_stats(self, s, learner: Learner) -> dict:
        levels = [lv for (lv,) in s.execute(select(ConceptState.level).where(ConceptState.learner_id == learner.learner_id))]
        return {"xp": learner.xp, "sections_completed": learner.sections_completed, "modules_completed": learner.modules_completed,
                "perfect_quizzes": learner.perfect_quizzes, "best_combo": learner.best_combo, "longest_streak": learner.longest_streak,
                "concepts_proficient": sum(lv in rules.PROFICIENT_PLUS for lv in levels), "concepts_mastered": sum(lv == "mastered" for lv in levels)}

    def _grant_badges(self, s, learner, document_id, now) -> list[dict]:
        have = {r for (r,) in s.execute(select(BadgeAward.badge_id).where(BadgeAward.learner_id == learner.learner_id))}
        new = rules.earned_badges(self._badge_stats(s, learner), have)
        for badge in new:
            s.add(BadgeAward(learner_id=learner.learner_id, badge_id=badge["id"], document_id=document_id, awarded_at=now))
        return [rules.public_badge(b, now.isoformat()) for b in new]

    def stats(self, learner_id: str, tz: str | None = None) -> dict:
        now = utcnow()
        today = today_for(tz, now)
        with self.db.sessions.begin() as s:
            learner = self._learner(s, learner_id, now, today)
            earned = self._badges(s, learner_id)
            have = {b["id"] for b in earned}
            streak = rules.streak_view(learner.streak_days, learner.last_active, learner.freezes, today)
            docs = s.scalar(select(func.count()).select_from(DocState).where(DocState.learner_id == learner_id))
            return {"learner_id": learner_id, **rules.level_info(learner.xp), "streak_days": streak["streak_days"], "streak": streak,
                    "longest_streak": learner.longest_streak, "badges": earned,
                    "badge_catalog": [{**rules.public_badge(b), "earned": b["id"] in have} for b in rules.BADGES],
                    "totals": {"sections_completed": learner.sections_completed, "modules_completed": learner.modules_completed,
                               "quizzes_passed": learner.quizzes_passed, "perfect_quizzes": learner.perfect_quizzes, "documents": docs or 0}}
