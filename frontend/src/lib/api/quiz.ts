// Quiz API client. Mirrors backend/app/quiz/models.py. Only appends to the shared API surface.
import { API_URL } from "../api";
import { getLearnerId } from "./progress";

export type QType = "single" | "truefalse" | "ordering" | "matching" | "short";

export type QuizItem = {
  id: string;
  type: QType;
  prompt: string;
  options: string[];
  items: string[];
  left: string[];
  right: string[];
  concept_id: string;
  concept_name: string;
  difficulty: 1 | 2 | 3;
  source_page: number;
  section_id: string | null;
  variant_of: string | null;
  points: number;
};

export type Progress = {
  answered: number;
  correct: number;
  total: number;
  level: number;
  streak: number;
  combo: number;
  score: number;
  points: number;
};

export type ConceptResult = { concept_id: string; concept_name: string; correct: number; total: number; mastered: boolean };

export type Summary = {
  score: number; // 0..1
  passed: boolean;
  pass_threshold: number;
  attempts: number;
  points: number;
  best_combo: number;
  concepts: ConceptResult[];
  weak_concepts: string[];
};

export type NextResponse = { done: boolean; item: QuizItem | null; progress: Progress; summary: Summary | null; session_id: string };

export type SourceRef = { page: number; section_id: string | null; excerpt: string; panel_id: string | null };

export type GradeResponse = {
  correct: boolean;
  score: number;
  grader: "exact" | "keyword" | "llm";
  feedback: string;
  explanation: string;
  correct_answer: string;
  concept_id: string;
  concept_name: string;
  source: SourceRef;
  progress: Progress | null;
  points_earned: number;
  session_id: string;
};

/** One learner response; set only the field that matches the question type. */
export type QuizAnswer = {
  selected_index?: number;
  selected_bool?: boolean;
  order?: string[];
  pairs?: Record<string, string>;
  text?: string;
};

/** Payload passed to the Quiz `onComplete` callback. `score` is 0-100 (send it as quiz_score). */
export type QuizCompletion = {
  score: number;
  passed: boolean;
  attempts: number;
  /** `correct` = every question on that concept was right; right/total give the counts. */
  concepts: { id: string; name: string; correct: boolean; right: number; total: number }[];
};

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const started = performance.now();
  let res: Response;
  try {
    res = await fetch(API_URL + path, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  } catch (error) {
    if (signal?.aborted) throw new Error("The quiz took too long to load.");
    console.error("[quiz-api] network error", path, error);
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  console.info(`[quiz-api] ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw new Error(data?.detail ?? `Request failed (${res.status}).`);
  return data as T;
}

export type NextOptions = {
  sessionId?: string;
  userId?: string;
  maxQuestions?: number;
  passThreshold?: number;
  retry?: boolean;
  reviewChapterIds?: string[];
};

export const nextQuestion = (chapterId: string, o: NextOptions = {}, signal?: AbortSignal) =>
  post<NextResponse>("/api/quiz/next", {
    chapter_id: chapterId,
    ...(o.sessionId && { session_id: o.sessionId }),
    user_id: o.userId ?? getLearnerId(), // same id as the progress API's X-Learner-Id
    ...(o.maxQuestions && { max_questions: o.maxQuestions }),
    ...(o.passThreshold !== undefined && { pass_threshold: o.passThreshold }),
    retry: o.retry ?? false,
    review_chapter_ids: o.reviewChapterIds ?? [],
  }, signal);

export const gradeAnswer = (chapterId: string, questionId: string, answer: QuizAnswer, o: { sessionId?: string; userId?: string; practice?: boolean } = {}) =>
  post<GradeResponse>("/api/quiz/grade", {
    chapter_id: chapterId,
    question_id: questionId,
    ...(o.sessionId && { session_id: o.sessionId }),
    user_id: o.userId ?? getLearnerId(), // same id as the progress API's X-Learner-Id
    practice: o.practice ?? false,
    ...answer,
  });

export const inlineQuestions = (chapterId: string, conceptId?: string, limit = 2) =>
  post<{ items: QuizItem[] }>("/api/quiz/inline", { chapter_id: chapterId, ...(conceptId && { concept_id: conceptId }), limit });
