// Client for the zs-progress backend (backend/app/progress/router.py). Only used when the document API is real;
// in mock mode (or on any failure) callers fall back to the localStorage model in lib/learning.ts.
import { API_URL } from "./api";
import { log, logError } from "./log";
import { getMode } from "./mode";
import type { LearnMode } from "./progress";

const LEARNER_KEY = "zs.learner.v1";
export const learnerId = (): string => {
  let id = localStorage.getItem(LEARNER_KEY);
  if (!id) {
    id = `l-${crypto.randomUUID().replace(/-/g, "").slice(0, 20)}`;
    localStorage.setItem(LEARNER_KEY, id);
  }
  return id;
};

const headers = (): HeadersInit => ({
  "Content-Type": "application/json",
  "X-Learner-Id": learnerId(),
  "X-Timezone": Intl.DateTimeFormat().resolvedOptions().timeZone,
});

export type ServerSection = { status: "locked" | "available" | "in_progress" | "completed"; read_pct?: number; quiz_passed?: boolean; unlock_hint?: string; attempts?: number };
export type ServerProgress = {
  mode: LearnMode;
  mode_chosen?: boolean;
  xp: number;
  streak_days?: number;
  modules: { id: string; title: string; completed: number; total: number }[];
  sections: Record<string, ServerSection>;
  current_section_id?: string | null;
  overall?: { completed: number; total: number; percent: number };
};
export type SectionResult = {
  unlocked?: string[];
  xp_gained?: number;
  badges?: unknown[];
  level_up?: boolean;
  module_result?: Record<string, unknown> | null;
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T | null> {
  if ((await getMode()) !== "real") return null;
  const started = performance.now();
  try {
    const res = await fetch(`${API_URL}${path}`, { method, credentials: "include", headers: headers(), body: body === undefined ? undefined : JSON.stringify(body) });
    log(`${method} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch (e) {
    logError("progress api failed", path, e);
    return null;
  }
}

const base = (id: string) => `/api/documents/${encodeURIComponent(id)}`;
export const fetchServerProgress = (id: string) => call<ServerProgress>("GET", `${base(id)}/progress`);
export const sendMode = (id: string, mode: LearnMode) => call("PUT", `${base(id)}/progress/mode`, { mode });
/** read_pct and quiz_score are 0-100. */
export const sendSection = (id: string, sid: string, body: { read_pct?: number; quiz_score?: number; quiz_passed?: boolean; has_quiz?: boolean; time_spent_sec?: number; concepts?: string[] }) =>
  call<SectionResult>("POST", `${base(id)}/sections/${encodeURIComponent(sid)}/progress`, body);
