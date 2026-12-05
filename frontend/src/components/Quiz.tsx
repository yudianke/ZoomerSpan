"use client";

import { useState } from "react";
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
  const [selected, setSelected] = useState<number | null>(null);

  return (
    <section className="ink-box bg-sun p-5">
      <h2 className="display text-2xl">Checkpoint</h2>
      <fieldset disabled={busy || result !== null}>
        <legend className="mt-2 text-lg font-bold">{quiz.question}</legend>
        {quiz.options.map((option, i) => (
          <label key={i} className={`mt-2 flex cursor-pointer gap-3 border-3 border-ink p-3 ${selected === i ? "bg-ink text-white" : "bg-white"}`}>
            <input type="radio" name={quiz.id} checked={selected === i} onChange={() => setSelected(i)} />
            {option}
          </label>
        ))}
      </fieldset>

      {result ? (
        <div role="status" className="mt-4 border-3 border-ink bg-white p-4">
          <p className="display text-2xl">{result.correct ? "Correct!" : "Not quite"}</p>
          <p className="mt-1">{result.feedback}</p>
          <button type="button" onClick={onContinue} className="btn mt-3 bg-punch text-white">
            {result.correct ? "Continue the adventure" : "Try a new angle"}: {result.next_chapter.title}
          </button>
        </div>
      ) : offline ? (
        <p className="mt-3 font-bold">Grading needs the backend. This is an offline sample.</p>
      ) : (
        <button type="button" disabled={selected === null || busy} onClick={() => selected !== null && onSubmit(selected)} className="btn mt-4 bg-white">
          {busy ? "Writing your next chapter…" : "Submit answer"}
        </button>
      )}
    </section>
  );
}
