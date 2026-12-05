"use client";

import { useState } from "react";
import { useT } from "@/i18n/useI18n";
import type { AnswerResponse, AnswerSource, Quiz as QuizData } from "@/lib/types";
import type { QuizCompletion } from "@/lib/api/quiz";
import SectionQuiz from "./quiz/SectionQuiz";

type Props = {
  // Legacy checkpoint (one question, graded by /api/answer, then the next chapter). Omit to show only the section quiz.
  quiz?: QuizData;
  result?: AnswerResponse | null;
  busy?: boolean;
  offline?: boolean;
  onSubmit?: (index: number) => void;
  onContinue?: () => void;
  // Section quiz (adaptive, 5 question types, pass verdict). Rendered when chapterId is set and not offline.
  chapterId?: string;
  mode?: "free" | "gated";
  passThreshold?: number;
  userId?: string;
  reviewChapterIds?: string[];
  onComplete?: (result: QuizCompletion) => void;
  onSkip?: () => void;
  onOpenPage?: (page: number, sectionId: string | null, quote?: string) => void;
  onOpenPanel?: (panelId: string) => void;
};

export default function Quiz({ quiz, result = null, busy = false, offline = false, onSubmit, onContinue, chapterId, ...section }: Props) {
  return (
    <>
      {quiz && onSubmit && onContinue && <Checkpoint quiz={quiz} result={result} busy={busy} offline={offline} onSubmit={onSubmit} onContinue={onContinue} onOpenPage={section.onOpenPage} onOpenPanel={section.onOpenPanel} />}
      {chapterId && !offline && <div className={quiz ? "mt-6" : ""}><SectionQuiz chapterId={chapterId} {...section} /></div>}
    </>
  );
}

type CheckpointProps = Required<Pick<Props, "quiz" | "result" | "busy" | "offline" | "onSubmit" | "onContinue">> & Pick<Props, "onOpenPage" | "onOpenPanel">;

function Checkpoint({ quiz, result, busy, offline, onSubmit, onContinue, onOpenPage, onOpenPanel }: CheckpointProps) {
  const t = useT();
  const [selected, setSelected] = useState<number | null>(null);
  const detail = result as (AnswerResponse & AnswerSource) | null;

  return (
    <section className="card bg-sky p-6">
      <h2 className="text-2xl font-bold">{t("quiz.checkpoint")}</h2>
      <fieldset disabled={busy || result !== null}>
        <legend className="mt-2 text-lg font-bold">{quiz.question}</legend>
        {quiz.options.map((option, i) => (
          <label key={i} className={`mt-2 flex cursor-pointer gap-3 rounded-lg border p-3 ${selected === i ? "border-brand bg-white ring-2 ring-brand" : "border-line bg-white"}`}>
            <input type="radio" name={quiz.id} checked={selected === i} onChange={() => setSelected(i)} />
            {option}
          </label>
        ))}
      </fieldset>

      {result ? (
        <div role="status" className="card mt-4 p-4">
          <p className="text-2xl font-bold">{result.correct ? t("quiz.correct") : t("quiz.wrong")}</p>
          <p className="mt-1">{result.feedback}</p>
          {!result.correct && detail?.source_page != null && (
            <>
              {detail.source_excerpt && <blockquote className="mt-2 border-l-4 border-brand pl-3 text-sm text-muted">“{detail.source_excerpt}” (page {detail.source_page})</blockquote>}
              <p className="mt-2 flex flex-wrap gap-3">
                <button type="button" className="btn btn-outline !py-1.5" onClick={() => (onOpenPage ? onOpenPage(detail.source_page!, detail.section_id ?? null) : (window.location.hash = `page-${detail.source_page}`))}>Back to source, page {detail.source_page}</button>
                {detail.panel_id && <button type="button" className="btn btn-outline !py-1.5" onClick={() => (onOpenPanel ? onOpenPanel(detail.panel_id!) : document.getElementById(`panel-${detail.panel_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }))}>Back to the comic panel</button>}
              </p>
            </>
          )}
          <button type="button" onClick={onContinue} className="btn btn-primary mt-3">
            {result.correct ? t("quiz.continueRight") : t("quiz.continueWrong")}: {result.next_chapter.title}
          </button>
        </div>
      ) : offline ? (
        <p className="mt-3 font-bold">{t("quiz.offline")}</p>
      ) : (
        <button type="button" disabled={selected === null || busy} onClick={() => selected !== null && onSubmit(selected)} className="btn btn-primary mt-4">
          {busy ? t("quiz.writing") : t("quiz.submit")}
        </button>
      )}
    </section>
  );
}
