"use client";

import { useState } from "react";
import { useT } from "@/i18n/useI18n";
import type { AnswerResponse, Quiz as QuizData } from "@/lib/types";

type Props = {
  quiz: QuizData;
  result: AnswerResponse | null;
  busy: boolean;
  offline: boolean;
  onSubmit: (index: number) => void;
  onContinue: () => void;
};

export default function Quiz({ quiz, result, busy, offline, onSubmit, onContinue }: Props) {
  const t = useT();
  const [selected, setSelected] = useState<number | null>(null);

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
