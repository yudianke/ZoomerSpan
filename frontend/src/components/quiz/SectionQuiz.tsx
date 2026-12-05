"use client";

import { useCallback, useRef, useState } from "react";
import {
  gradeAnswer, nextQuestion,
  type GradeResponse, type Progress, type QuizAnswer, type QuizCompletion, type QuizItem, type Summary,
} from "@/lib/api/quiz";
import QuestionInput, { orderingDefault } from "./QuestionInput";

export type SectionQuizProps = {
  chapterId: string;
  /** "free": the learner may skip. "gated": the quiz must be passed to continue (no skip button). */
  mode?: "free" | "gated";
  /** 0..1, default from the backend (QUIZ_PASS_THRESHOLD, 0.7). */
  passThreshold?: number;
  userId?: string;
  maxQuestions?: number;
  /** Earlier chapters whose concepts get mixed in (spaced review). */
  reviewChapterIds?: string[];
  /** Fires every time an attempt finishes. */
  onComplete?: (result: QuizCompletion) => void;
  onSkip?: () => void;
  /** `quote` is the source excerpt of the missed question, used to highlight the passage. */
  onOpenPage?: (page: number, sectionId: string | null, quote?: string) => void;
  onOpenPanel?: (panelId: string) => void;
};

/** First question request may build the bank on the server (live LLM ~12 s): show progress, give up after 30 s. */
export const QUIZ_LOAD_TIMEOUT_MS = 30_000;

type Stage = "intro" | "ask" | "feedback" | "summary";
const TYPE_LABEL: Record<string, string> = { single: "Multiple choice", truefalse: "True / False", ordering: "Put in order", matching: "Match", short: "Short answer" };

function scrollToPanel(id: string) {
  const el = document.getElementById(`panel-${id}`) ?? document.getElementById(id);
  el?.scrollIntoView({ behavior: "smooth", block: "center" });
  el?.classList.add("quiz-pop");
  setTimeout(() => el?.classList.remove("quiz-pop"), 800);
}

export default function SectionQuiz({
  chapterId, mode = "free", passThreshold, userId, maxQuestions = 5, reviewChapterIds, onComplete, onSkip, onOpenPage, onOpenPanel,
}: SectionQuizProps) {
  const [stage, setStage] = useState<Stage>("intro");
  const [session, setSession] = useState<string>("");
  const [item, setItem] = useState<QuizItem | null>(null);
  const [answer, setAnswer] = useState<QuizAnswer | null>(null);
  const [graded, setGraded] = useState<GradeResponse | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [timedOut, setTimedOut] = useState(false);
  const lastLoad = useRef<{ sid: string | undefined; retry: boolean }>({ sid: undefined, retry: false });
  const [retrying, setRetrying] = useState(false);
  const [flash, setFlash] = useState(0); // re-keys the animation per answer
  const sessionRef = useRef("");

  const load = useCallback(async (sid: string | undefined, retry: boolean) => {
    setBusy(true);
    setError("");
    setTimedOut(false);
    lastLoad.current = { sid, retry };
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), QUIZ_LOAD_TIMEOUT_MS);
    const started = performance.now();
    try {
      const res = await nextQuestion(chapterId, { sessionId: sid, userId, maxQuestions, passThreshold, retry, reviewChapterIds }, controller.signal);
      console.info(`[quiz] next question ready in ${Math.round(performance.now() - started)}ms`);
      sessionRef.current = res.session_id;
      setSession(res.session_id);
      setProgress(res.progress);
      if (res.done && res.summary) {
        setSummary(res.summary);
        setStage("summary");
        onComplete?.({
          score: Math.round(res.summary.score * 100), passed: res.summary.passed, attempts: res.summary.attempts,
          concepts: res.summary.concepts.map((c) => ({ id: c.concept_id, name: c.concept_name, correct: c.mastered, right: c.correct, total: c.total })),
        });
      } else if (res.item) {
        setItem(res.item);
        setAnswer(res.item.type === "ordering" ? orderingDefault(res.item) : null);
        setGraded(null);
        setStage("ask");
      }
    } catch (e) {
      console.warn("[quiz] load failed", controller.signal.aborted ? "timeout" : e);
      setTimedOut(controller.signal.aborted);
      setError(e instanceof Error ? e.message : "Could not load the quiz.");
    } finally {
      clearTimeout(timer);
      setBusy(false);
    }
  }, [chapterId, userId, maxQuestions, passThreshold, reviewChapterIds, onComplete]);

  const start = (retry: boolean) => {
    const sid = "s" + Math.random().toString(36).slice(2, 12);
    setRetrying(retry);
    setSummary(null);
    return load(sid, retry);
  };

  async function submit() {
    if (!item || !answer) return;
    setBusy(true);
    setError("");
    try {
      const res = await gradeAnswer(chapterId, item.id, answer, { sessionId: sessionRef.current, userId });
      setGraded(res);
      if (res.progress) setProgress((prev) => ({ ...res.progress!, total: prev?.total ?? res.progress!.total }));
      setFlash((n) => n + 1);
      setStage("feedback");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not grade your answer.");
    } finally {
      setBusy(false);
    }
  }

  const openPage = (page: number, sectionId: string | null, quote?: string) => (onOpenPage ? onOpenPage(page, sectionId, quote) : (window.location.hash = `page-${page}`));
  const total = progress?.total ?? maxQuestions;

  return (
    <section className="card bg-sky p-6" aria-labelledby="section-quiz-title" data-testid="section-quiz">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="section-quiz-title" className="text-2xl font-bold">Section quiz</h2>
        {progress && stage !== "intro" && (
          <div className="flex items-center gap-2 text-sm font-bold" aria-live="polite">
            <span className="rounded-full bg-white px-3 py-1">Lv {progress.level}</span>
            {progress.combo >= 2 && <span key={`c${progress.combo}`} className="quiz-pop rounded-full bg-amber-100 px-3 py-1 text-amber-800" data-testid="combo">🔥 {progress.combo} combo</span>}
            <span className="rounded-full bg-white px-3 py-1" data-testid="points">{progress.points} pts</span>
          </div>
        )}
      </div>

      {busy && stage === "intro" && <p role="status" className="mt-3 text-sm text-muted">Preparing your quiz… the first time this can take up to 30 seconds.</p>}
      {error && (
        <div role="alert" className="mt-3 rounded-lg border border-red-300 bg-red-50 p-3 font-bold text-red-800">
          {error}
          {timedOut && <button type="button" className="btn btn-primary ml-3 !py-1" onClick={() => load(lastLoad.current.sid, lastLoad.current.retry)}>Try again</button>}
        </div>
      )}

      {stage === "intro" && (
        <div className="mt-3">
          <p>Answer {maxQuestions} questions on this section. {mode === "gated" ? "Pass to unlock the next section." : "You can skip this and come back later."}</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => start(false)}>{busy ? "Preparing your quiz…" : "Start quiz"}</button>
            {mode === "free" && <button type="button" className="btn btn-outline" onClick={onSkip}>Skip</button>}
          </div>
        </div>
      )}

      {(stage === "ask" || stage === "feedback") && item && (
        <div className="mt-3">
          <div className="h-2 overflow-hidden rounded-full bg-white" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={progress?.answered ?? 0} aria-label="Quiz progress">
            <div className="h-full rounded-full bg-brand transition-all duration-500" style={{ width: `${((progress?.answered ?? 0) / total) * 100}%` }} />
          </div>
          <p className="mt-3 text-sm font-bold text-muted">
            Question {(progress?.answered ?? 0) + (stage === "ask" ? 1 : 0)} of {total} · {TYPE_LABEL[item.type]} · {item.concept_name} · {"★".repeat(item.difficulty)}
            {item.variant_of && <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-amber-800">Another angle on a missed idea</span>}
            {item.id.startsWith("r_") && <span className="ml-2 rounded bg-white px-2 py-0.5">Review</span>}
          </p>
          <div key={item.id}>
            <h3 className="mt-1 text-lg font-bold">{item.prompt}</h3>
            <QuestionInput key={item.id} item={item} disabled={stage === "feedback" || busy} onChange={setAnswer} />
          </div>

          {stage === "ask" && (
            <button type="button" className="btn btn-primary mt-4" disabled={!answer || busy} onClick={submit}>{busy ? "Checking…" : "Check answer"}</button>
          )}

          {stage === "feedback" && graded && (
            <div role="status" key={flash} className={`card relative mt-4 p-4 ${graded.correct ? "quiz-pop border-green-500" : "quiz-shake border-red-400"}`} data-testid="feedback">
              {graded.points_earned > 0 && <span key={flash} className="quiz-float absolute right-4 top-2 text-xl font-bold text-green-700">+{graded.points_earned}</span>}
              <p className={`text-2xl font-bold ${graded.correct ? "text-green-700" : "text-red-700"}`}>{graded.correct ? "Correct!" : "Not quite"}</p>
              <p className="mt-1">{graded.feedback}</p>
              {!graded.correct && (
                <>
                  <p className="mt-2"><span className="font-bold">Answer:</span> {graded.correct_answer}</p>
                  <blockquote className="mt-2 border-l-4 border-brand pl-3 text-sm text-muted">“{graded.source.excerpt}” <span className="whitespace-nowrap">(page {graded.source.page})</span></blockquote>
                  <p className="mt-3 flex flex-wrap gap-3">
                    <button type="button" className="btn btn-outline !py-1.5" onClick={() => openPage(graded.source.page, graded.source.section_id, graded.source.excerpt)}>Back to source, page {graded.source.page}</button>
                    {graded.source.panel_id && (
                      <button type="button" className="btn btn-outline !py-1.5" onClick={() => (onOpenPanel ?? scrollToPanel)(graded.source.panel_id!)}>Back to the comic panel</button>
                    )}
                  </p>
                </>
              )}
              <button type="button" className="btn btn-primary mt-4" disabled={busy} onClick={() => load(session, retrying)}>{busy ? "Loading…" : "Next"}</button>
            </div>
          )}
        </div>
      )}

      {stage === "summary" && summary && (
        <div role="status" className="card quiz-pop mt-4 p-5" data-testid="summary">
          <p className={`text-3xl font-bold ${summary.passed ? "text-green-700" : "text-red-700"}`}>{summary.passed ? "Level cleared!" : "Not passed yet"}</p>
          <p className="mt-1 text-lg">Score {Math.round(summary.score * 100)}% (pass at {Math.round(summary.pass_threshold * 100)}%) · {summary.points} pts · best combo {summary.best_combo} · attempt {summary.attempts}</p>
          <ul className="mt-3 space-y-1">
            {summary.concepts.map((c) => (
              <li key={c.concept_id}>{c.mastered ? "✅" : "⚠️"} {c.concept_name}: {c.correct}/{c.total}</li>
            ))}
          </ul>
          {!summary.passed && <p className="mt-2 text-sm text-muted">Retrying gives you fresh variants of the questions.</p>}
          <div className="mt-4 flex flex-wrap gap-3">
            {!summary.passed && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => start(true)}>Retry with new questions</button>}
            {summary.passed && <button type="button" className="btn btn-outline" disabled={busy} onClick={() => start(true)}>Practice again</button>}
            {!summary.passed && mode === "free" && <button type="button" className="btn btn-outline" onClick={onSkip}>Skip for now</button>}
          </div>
        </div>
      )}
    </section>
  );
}
