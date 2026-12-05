"use client";

import Link from "next/link";
import type { ReviewAnswer } from "@/lib/api/review";
import { useReviewT } from "./strings";

/** End-of-session settlement: what was reviewed, XP, streak, mastery changes and tomorrow's load. */
export default function ReviewSummary({ answers, failed, onMore }: { answers: ReviewAnswer[]; failed: number; onMore?: () => void }) {
  const t = useReviewT();
  const last = answers[answers.length - 1];
  const xp = answers.reduce((n, a) => n + a.xp_gained, 0);
  const recalled = answers.filter((a) => a.correct).length;
  const tomorrow = last?.tomorrow_count ?? 0;
  const changes = new Map<string, ReviewAnswer["concept"]>();
  answers.forEach((a) => changes.set(a.concept.name, a.concept));
  return (
    <section className="card quiz-pop p-6 text-center sm:p-8" aria-live="polite">
      <h2 className="text-3xl font-extrabold">{t("doneTitle")}</h2>
      <p className="mt-1 text-muted">{t("doneCount", { n: answers.length + failed })}</p>
      <dl className="mt-6 grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl bg-sky p-4"><dt className="text-sm text-muted">{t("recalled")}</dt><dd className="text-2xl font-extrabold text-brand">{recalled} / {answers.length}</dd></div>
        <div className="rounded-xl bg-sky p-4"><dt className="text-sm text-muted">XP</dt><dd className="text-2xl font-extrabold text-brand">{t("xp", { n: xp })}</dd></div>
        <div className="rounded-xl bg-sky p-4"><dt className="text-sm text-muted">&nbsp;</dt><dd className="text-2xl font-extrabold text-brand">{t("streak", { n: last?.streak_days ?? 0 })}</dd></div>
      </dl>
      {answers.some((a) => a.level_up) && <p className="mt-4 font-bold text-emerald-700">{t("levelUp", { n: last.level })}</p>}
      {changes.size > 0 && (
        <div className="mt-6 text-left">
          <h3 className="font-bold">{t("concepts")}</h3>
          <ul className="mt-2 grid gap-1">
            {[...changes.values()].map((c) => (
              <li key={c.name} className="flex justify-between rounded-lg bg-soft px-3 py-2 text-sm">
                <span>{c.name}</span>
                <span className="font-bold text-brand">{c.previous_level && c.previous_level !== c.level ? `${c.previous_level} → ${c.level}` : c.level}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {failed > 0 && <p role="alert" className="mt-4 text-red-700">{t("saveFailed", { n: failed })}</p>}
      <p className="mt-6 text-xl font-bold">{tomorrow > 0 ? t("tomorrow", { n: tomorrow }) : t("tomorrowNone")}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        {onMore && <button type="button" className="btn btn-primary" onClick={onMore}>{t("again2")}</button>}
        <Link href="/" className="btn btn-outline">{t("toLibrary")}</Link>
      </div>
    </section>
  );
}
