// Learning model: modules (chapters) -> lessons (sections), completion, locking, XP.
// Mirrors the contract of GET /api/documents/{id}/progress (owned by zs-progress). Until that backend lands the
// state is derived from the localStorage progress store; swap `deriveProgress` for the API response then.
import { log } from "./log";
import { patchSection, touchStreak, updateProgress, type DocProgress, type LearnMode } from "./progress";
import type { DocumentDetail, Section } from "./types";

export type LessonState = "locked" | "available" | "in_progress" | "completed";
export type Module = { id: string; title: string; lessons: Section[]; objectives: string; minutes: number };
export type ProgressView = {
  mode: LearnMode;
  xp: number;
  streak_days: number;
  modules: { id: string; title: string; completed: number; total: number }[];
  sections: Record<string, { status: LessonState; read_pct: number; quiz_passed: boolean }>;
};

export const XP = { read: 10, quizPass: 20 };

/** Level-1 sections are modules; their leaf descendants are lessons (a childless module is its own lesson). */
export function buildModules(doc: DocumentDetail): Module[] {
  const mods: Module[] = [];
  let cur: Module | null = null;
  doc.sections.forEach((s, i) => {
    const hasKids = doc.sections[i + 1] && doc.sections[i + 1].level > s.level;
    if (s.level <= 1) {
      cur = { id: s.id, title: s.title, lessons: [], objectives: "", minutes: 0 };
      mods.push(cur);
      if (!hasKids) cur.lessons.push(s);
    } else if (!hasKids) {
      if (!cur) {
        cur = { id: "m0", title: "Contents", lessons: [], objectives: "", minutes: 0 };
        mods.push(cur);
      }
      cur.lessons.push(s);
    }
  });
  for (const m of mods) {
    m.minutes = Math.max(2, Math.round(m.lessons.reduce((n, l) => n + l.word_count, 0) / 220 / 2));
    const names = m.lessons.slice(0, 3).map((l) => l.title.replace(/^[\d.]+\s*/, "").toLowerCase());
    m.objectives = names.length ? `You will learn: ${names.join(", ")}${m.lessons.length > 3 ? ", and more" : ""}.` : "";
  }
  return mods;
}

export const lessonsOf = (mods: Module[]) => mods.flatMap((m) => m.lessons);

export function deriveProgress(doc: DocumentDetail, p: DocProgress | undefined, streak: number): ProgressView {
  const mode = p?.mode ?? "free";
  const mods = buildModules(doc);
  const lessons = lessonsOf(mods);
  const sections: ProgressView["sections"] = {};
  let prevDone = true;
  for (const l of lessons) {
    const sp = p?.sections[l.id];
    const read = sp?.readPct ?? 0;
    const passed = !!sp?.quiz?.correct;
    const done = read >= 1 && (passed || !!sp?.skipped);
    const completed = read >= 1 && passed;
    const locked = mode === "mandatory" && !prevDone;
    sections[l.id] = { status: locked ? "locked" : completed ? "completed" : read > 0 || sp?.panel ? "in_progress" : "available", read_pct: read, quiz_passed: passed };
    prevDone = mode === "mandatory" ? completed : done;
  }
  return {
    mode,
    xp: p?.xp ?? 0,
    streak_days: streak,
    modules: mods.map((m) => ({ id: m.id, title: m.title, total: m.lessons.length, completed: m.lessons.filter((l) => sections[l.id].status === "completed").length })),
    sections,
  };
}

export function setMode(docId: string, mode: LearnMode) {
  log("learning mode", docId, mode);
  updateProgress(docId, (p) => { p.mode = mode; });
}

export type Award = { xp: number; badges: string[] };

function award(docId: string, xp: number, badge?: string): Award {
  let badges: string[] = [];
  updateProgress(docId, (p) => {
    p.xp = (p.xp ?? 0) + xp;
    if (badge && !(p.badges ?? []).includes(badge)) {
      p.badges = [...(p.badges ?? []), badge];
      badges = [badge];
    }
  });
  touchStreak();
  return { xp, badges };
}

/** The comic's end page was reached. */
export function recordRead(docId: string, sid: string, already: boolean, spentMs: number): Award {
  patchSection(docId, sid, { readPct: 1, spentMs });
  log("read complete", docId, sid);
  return already ? { xp: 0, badges: [] } : award(docId, XP.read, "first-comic");
}

export function recordQuiz(docId: string, sid: string, correct: boolean, already: boolean): Award {
  patchSection(docId, sid, { quiz: { correct }, skipped: false });
  log("quiz", docId, sid, correct);
  return correct && !already ? award(docId, XP.quizPass, "first-pass") : { xp: 0, badges: [] };
}

export const skipQuiz = (docId: string, sid: string) => patchSection(docId, sid, { skipped: true });

export const BADGES: Record<string, string> = { "first-comic": "First comic read", "first-pass": "First quiz passed", "module-clear": "Module cleared" };

export function awardModuleClear(docId: string, moduleId: string): Award {
  return award(docId, 50, `module-clear:${moduleId}`);
}

export const unlockHint = (doc: DocumentDetail, mods: Module[], sid: string) => {
  const lessons = lessonsOf(mods);
  const i = lessons.findIndex((l) => l.id === sid);
  return i > 0 ? `Read “${lessons[i - 1].title}” and pass its quiz to unlock.` : "";
};
