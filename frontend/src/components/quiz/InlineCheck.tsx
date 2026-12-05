"use client";

import { useState } from "react";
import { gradeAnswer, type GradeResponse, type QuizAnswer, type QuizItem } from "@/lib/api/quiz";
import QuestionInput from "./QuestionInput";

export type InlineCheckProps = {
  chapterId: string;
  /** One item from POST /api/quiz/inline (see `inlineQuestions`). */
  question: QuizItem;
  /** The answer stays hidden until the parent sets this (e.g. when the reader reaches the next page). */
  reveal?: boolean;
  /** Called once the learner picks an answer; ungraded practice, never affects the quiz score. */
  onAnswer?: (answer: QuizAnswer, result: GradeResponse | null) => void;
  userId?: string;
};

/** Embedded retrieval-practice question for between comic panels. */
export default function InlineCheck({ chapterId, question, reveal = false, onAnswer, userId }: InlineCheckProps) {
  const [done, setDone] = useState(false);
  const [result, setResult] = useState<GradeResponse | null>(null);

  async function pick(answer: QuizAnswer | null) {
    if (!answer || done) return;
    setDone(true);
    let graded: GradeResponse | null = null;
    try {
      graded = await gradeAnswer(chapterId, question.id, answer, { userId, practice: true });
      setResult(graded);
    } catch (e) {
      console.error("[inline-check] grading failed", e);
    }
    onAnswer?.(answer, graded);
  }

  return (
    <aside className="card bg-sky p-4" aria-label="Quick check" data-testid="inline-check">
      <p className="text-sm font-bold uppercase tracking-wide text-brand">Quick check · not scored</p>
      <p className="mt-1 font-bold">{question.prompt}</p>
      <QuestionInput item={question} disabled={done} onChange={pick} />
      {done && !reveal && <p className="mt-2 text-sm text-muted">Answer saved. The answer is revealed on the next page.</p>}
      {done && reveal && result && (
        <p role="status" className="mt-2 font-bold">{result.correct ? "Right! " : "Not quite. "}<span className="font-normal">{result.explanation}</span></p>
      )}
    </aside>
  );
}
