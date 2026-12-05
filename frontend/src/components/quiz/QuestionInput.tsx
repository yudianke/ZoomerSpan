"use client";

import { useState } from "react";
import type { QuizAnswer, QuizItem } from "@/lib/api/quiz";

type Props = { item: QuizItem; disabled: boolean; onChange: (answer: QuizAnswer | null) => void };

const choice = (on: boolean) =>
  `flex w-full cursor-pointer items-center gap-3 rounded-lg border p-3 text-left transition ${on ? "border-brand bg-white ring-2 ring-brand" : "border-line bg-white hover:border-brand"}`;

/** Renders the input for one question type and reports the learner's answer (null while incomplete). */
export default function QuestionInput({ item, disabled, onChange }: Props) {
  const [index, setIndex] = useState<number | null>(null);
  const [flag, setFlag] = useState<boolean | null>(null);
  const [order, setOrder] = useState<string[]>(item.items);
  const [pairs, setPairs] = useState<Record<string, string>>({});
  const [text, setText] = useState("");

  if (item.type === "single") {
    return (
      <div role="radiogroup" aria-label={item.prompt} className="mt-3 space-y-2">
        {item.options.map((option, i) => (
          <button key={i} type="button" role="radio" aria-checked={index === i} disabled={disabled} className={choice(index === i)}
            onClick={() => { setIndex(i); onChange({ selected_index: i }); }}>
            <span className="grid size-6 shrink-0 place-items-center rounded-full border border-line text-xs font-bold">{String.fromCharCode(65 + i)}</span>
            {option}
          </button>
        ))}
      </div>
    );
  }

  if (item.type === "truefalse") {
    return (
      <div role="radiogroup" aria-label={item.prompt} className="mt-3 grid grid-cols-2 gap-3">
        {[true, false].map((v) => (
          <button key={String(v)} type="button" role="radio" aria-checked={flag === v} disabled={disabled}
            className={`${choice(flag === v)} justify-center text-lg font-bold`}
            onClick={() => { setFlag(v); onChange({ selected_bool: v }); }}>
            {v ? "True" : "False"}
          </button>
        ))}
      </div>
    );
  }

  if (item.type === "ordering") {
    const move = (from: number, to: number) => {
      const next = [...order];
      [next[from], next[to]] = [next[to], next[from]];
      setOrder(next);
      onChange({ order: next });
    };
    // The shuffled start order is a valid (incomplete) answer only after the learner touches it.
    return (
      <ol aria-label="Arrange in order" className="mt-3 space-y-2">
        {order.map((step, i) => (
          <li key={step} className="flex items-center gap-2 rounded-lg border border-line bg-white p-2">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand text-xs font-bold text-white">{i + 1}</span>
            <span className="flex-1">{step}</span>
            <button type="button" aria-label={`Move "${step}" up`} disabled={disabled || i === 0} className="btn btn-outline !px-3 !py-1" onClick={() => move(i, i - 1)}>↑</button>
            <button type="button" aria-label={`Move "${step}" down`} disabled={disabled || i === order.length - 1} className="btn btn-outline !px-3 !py-1" onClick={() => move(i, i + 1)}>↓</button>
          </li>
        ))}
      </ol>
    );
  }

  if (item.type === "matching") {
    const set = (left: string, right: string) => {
      const next = { ...pairs, [left]: right };
      setPairs(next);
      onChange(Object.keys(next).length === item.left.length && Object.values(next).every(Boolean) ? { pairs: next } : null);
    };
    return (
      <div className="mt-3 space-y-2">
        {item.left.map((left) => (
          <label key={left} className="flex flex-col gap-1 rounded-lg border border-line bg-white p-3 sm:flex-row sm:items-center">
            <span className="flex-1 font-bold">{left}</span>
            <select value={pairs[left] ?? ""} disabled={disabled} onChange={(e) => set(left, e.target.value)} className="rounded-lg border border-line p-2 sm:max-w-xs">
              <option value="">Choose a match…</option>
              {item.right.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        ))}
      </div>
    );
  }

  return (
    <textarea aria-label="Your answer" value={text} disabled={disabled} rows={4} maxLength={2000} placeholder="Write your answer in a sentence or two…"
      className="mt-3 w-full rounded-lg border border-line bg-white p-3"
      onChange={(e) => { setText(e.target.value); onChange(e.target.value.trim() ? { text: e.target.value } : null); }} />
  );
}

/** True when the shuffled start order should count as an answer once the learner confirms it. */
export const orderingDefault = (item: QuizItem): QuizAnswer => ({ order: item.items });
