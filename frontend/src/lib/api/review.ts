// Client for the spaced-review backend (backend/app/review). Identity: X-Learner-Id, same as the progress API.
import { API_URL } from "../api";
import { log, logError } from "../log";
import { getLearnerId as learnerId } from "./progress";

export type Grade = "again" | "hard" | "good" | "easy";
export type ReviewCard = {
  id: string;
  kind: "concept" | "quiz" | "panel";
  document_id: string;
  concept: string;
  is_new: boolean;
  reps: number;
  front: { text: string; options?: string[]; image_url?: string; alt?: string };
  back: { text: string; explanation?: string | null; source?: string | null };
};
export type ReviewQueue = { due_count: number; new_count: number; tomorrow_count: number; cards: ReviewCard[] };
export type ReviewAnswer = {
  card_id: string;
  grade: Grade;
  correct: boolean;
  interval_days: number;
  remaining: number;
  tomorrow_count: number;
  xp_gained: number;
  xp: number;
  level: number;
  level_up: boolean;
  streak_days: number;
  badges: { id: string; title: string }[];
  concept: { name: string; level: string; previous_level: string | null };
};
export type ReviewStats = {
  due_count: number;
  tomorrow_count: number;
  forecast_7d: number[];
  total_cards: number;
  reviewed_today: number;
  retention_7d: number | null;
  streak_days: number;
  level: number;
  xp: number;
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const started = performance.now();
  const res = await fetch(`${API_URL}${path}`, {
    method,
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId(), "X-Timezone": Intl.DateTimeFormat().resolvedOptions().timeZone },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  log(`review ${method} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    logError("review api failed", path, data?.detail);
    throw new Error(data?.detail ?? `Request failed (${res.status}).`);
  }
  return data as T;
}

export const REVIEW_CHANGED = "zs-review-changed";
export const fetchQueue = () => call<ReviewQueue>("GET", "/api/review/queue");
export const fetchReviewStats = () => call<ReviewStats>("GET", "/api/review/stats");
export const answerCard = async (id: string, grade: Grade) => {
  const out = await call<ReviewAnswer>("POST", `/api/review/${id}/answer`, { grade });
  window.dispatchEvent(new Event(REVIEW_CHANGED));
  return out;
};
