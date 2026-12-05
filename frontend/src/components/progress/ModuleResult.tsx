import type { MasteryLevel, ModuleResultData } from "@/lib/api/progress";
import { BoltIcon, StarIcon } from "./icons";
import "./progress.css";

const LEVEL_CLS: Record<MasteryLevel, string> = {
  attempted: "bg-soft text-muted", familiar: "bg-sky text-brand", proficient: "bg-emerald-50 text-emerald-800", mastered: "bg-amber-100 text-amber-800",
};
const fmtTime = (s: number) => (s < 5 ? "<1 min" : s < 60 ? `${s}s` : `${Math.round(s / 60)} min`);

/** Module clear screen: score, time, XP and "x / y concepts at Proficient". */
export default function ModuleResult({ result, onContinue, continueLabel = "Next module", onReview }: {
  result: ModuleResultData; onContinue?: () => void; continueLabel?: string; onReview?: () => void;
}) {
  return (
    <section className="card zs-pop mx-auto max-w-xl p-8 text-center" aria-label="Module complete">
      <p className="text-sm font-bold uppercase tracking-wide text-muted">Module cleared</p>
      <h2 className="mt-1 text-3xl font-extrabold">{result.title}</h2>
      <div className="my-5 flex justify-center gap-2 text-amber-400" aria-label={`${result.stars} of 3 stars`}>
        {[1, 2, 3].map((n) => (
          <span key={n} className={n <= result.stars ? "zs-star" : "text-line"} style={{ animationDelay: `${n * 120}ms` }}><StarIcon size={44} filled={n <= result.stars} /></span>
        ))}
      </div>
      <dl className="grid grid-cols-3 gap-3">
        <div className="rounded-xl bg-soft p-3"><dt className="text-xs text-muted">Score</dt><dd className="text-2xl font-bold">{result.score === null ? "–" : `${result.score}%`}</dd></div>
        <div className="rounded-xl bg-soft p-3"><dt className="text-xs text-muted">Time</dt><dd className="text-2xl font-bold">{fmtTime(result.time_spent_sec)}</dd></div>
        <div className="rounded-xl bg-sky p-3"><dt className="text-xs text-muted">XP earned</dt><dd className="flex items-center justify-center gap-1 text-2xl font-bold text-brand"><BoltIcon size={18} />{result.xp_gained}</dd></div>
      </dl>
      {result.concepts_total > 0 && (
        <div className="mt-6 text-left">
          <p className="font-bold">{result.concepts_proficient} / {result.concepts_total} concepts at Proficient</p>
          <ul className="mt-2 flex flex-wrap gap-2">
            {result.concepts.map((c) => (
              <li key={c.concept} className={`rounded-full px-3 py-1 text-sm font-bold ${LEVEL_CLS[c.level]}`}>{c.concept}<span className="ml-1.5 font-normal capitalize opacity-80">{c.level}</span></li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-muted">Concept levels move with your answers, so you can raise them any time.</p>
        </div>
      )}
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        {onReview && <button type="button" className="btn btn-outline" onClick={onReview}>Review lessons</button>}
        {onContinue && <button type="button" className="btn btn-primary" onClick={onContinue}>{continueLabel}</button>}
      </div>
    </section>
  );
}
