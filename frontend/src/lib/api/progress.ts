import { API_URL } from "../api";

export type ProgressMode = "free" | "mandatory";
export type SectionStatus = "locked" | "available" | "in_progress" | "completed";
export type MasteryLevel = "attempted" | "familiar" | "proficient" | "mastered";

export type Badge = { id: string; title: string; description: string; icon: string; awarded_at?: string };
export type SectionProgress = {
  status: SectionStatus;
  read_pct: number; // 0-100
  quiz_passed: boolean;
  best_score: number | null; // 0-100
  attempts?: number;
  practice_attempts?: number;
  unlock_hint?: string | null;
};
export type StreakInfo = { streak_days: number; status: "new" | "active" | "at_risk" | "freeze_ready" | "restart"; freezes: number };
export type ModuleSummary = { id: string; title: string; completed: number; total: number };
export type DocumentProgress = {
  mode: ProgressMode;
  mode_chosen?: boolean;
  xp: number;
  level: number;
  xp_into_level?: number;
  xp_for_next?: number;
  streak_days: number;
  streak?: StreakInfo;
  modules: ModuleSummary[];
  sections: Record<string, SectionProgress>;
  badges: Badge[];
  overall?: { completed: number; total: number; percent: number };
  current_section_id?: string | null;
  concepts?: { concept: string; level: MasteryLevel }[];
  deadline?: { date: string; days_left: number; reminders: boolean } | null;
};
export type ModuleResultData = {
  module_id: string;
  title: string;
  score: number | null;
  stars: number;
  time_spent_sec: number;
  concepts: { concept: string; level: MasteryLevel }[];
  concepts_proficient: number;
  concepts_total: number;
  xp_gained: number;
  lessons: number;
};
export type SectionReport = {
  read_pct?: number;
  quiz_score?: number;
  quiz_passed?: boolean;
  quiz_kind?: "final" | "practice";
  has_quiz?: boolean;
  concepts?: (string | { id: string; correct: boolean })[];
  time_spent_sec?: number;
};
export type ReportResult = {
  section: SectionProgress & { id: string; completed: boolean };
  unlocked: string[];
  xp_gained: number;
  xp_breakdown?: { kind: string; xp: number }[];
  level_up: boolean;
  level: number;
  xp: number;
  badges: Badge[];
  streak_days?: number;
  freeze_used?: number;
  module_result?: ModuleResultData | null;
};
export type MeStats = {
  xp: number;
  level: number;
  xp_into_level: number;
  xp_for_next: number;
  streak_days: number;
  streak?: StreakInfo;
  longest_streak: number;
  badges: Badge[];
  badge_catalog: (Badge & { earned: boolean })[];
};

const KEY = "zs.learnerId";

/** Anonymous learner id, generated once and kept in localStorage. */
export function getLearnerId(): string {
  if (typeof window === "undefined") return "anonymous";
  let id = window.localStorage.getItem(KEY);
  if (!id) {
    id = `l-${crypto.randomUUID()}`;
    window.localStorage.setItem(KEY, id);
    console.info("[progress] new anonymous learner", id);
  }
  return id;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const started = performance.now();
  const headers = {
    "Content-Type": "application/json",
    "X-Learner-Id": getLearnerId(),
    "X-Timezone": Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
  let res: Response;
  try {
    res = await fetch(API_URL + path, { credentials: "include", ...init, headers });
  } catch (error) {
    console.error("[progress] network error", path, error);
    throw new Error(`Cannot reach the backend at ${API_URL}.`);
  }
  console.info(`[progress] ${init.method ?? "GET"} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(body?.detail ?? `Request failed (${res.status}).`);
  return body as T;
}

const doc = (id: string) => `/api/documents/${encodeURIComponent(id)}`;
export const getProgress = (documentId: string) => call<DocumentProgress>(`${doc(documentId)}/progress`);
export const setMode = (documentId: string, mode: ProgressMode) =>
  call<DocumentProgress>(`${doc(documentId)}/progress/mode`, { method: "PUT", body: JSON.stringify({ mode }) });
export const reportSection = (documentId: string, sectionId: string, report: SectionReport) =>
  call<ReportResult>(`${doc(documentId)}/sections/${encodeURIComponent(sectionId)}/progress`, { method: "POST", body: JSON.stringify(report) });
export const getModuleResult = (documentId: string, moduleId: string) =>
  call<ModuleResultData>(`${doc(documentId)}/modules/${encodeURIComponent(moduleId)}/result`);
export const getMyStats = () => call<MeStats>("/api/me/stats");
