"use client";

import type { Grade } from "@/lib/api/review";
import { useReviewT } from "./strings";

const GRADES: { grade: Grade; tone: string }[] = [
  { grade: "again", tone: "border-red-300 bg-red-50 text-red-800 hover:bg-red-100" },
  { grade: "hard", tone: "border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100" },
  { grade: "good", tone: "border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100" },
  { grade: "easy", tone: "border-sky-300 bg-sky text-brand-dark hover:bg-blue-100" },
];

/** Four self-assessment buttons: again, hard, good, easy (keys 1-4). */
export default function GradeButtons({ onGrade }: { onGrade: (g: Grade) => void }) {
  const t = useReviewT();
  return (
    <div role="group" aria-label={t("flipHint")} className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      {GRADES.map(({ grade, tone }, i) => (
        <button key={grade} type="button" onClick={() => onGrade(grade)} className={`rounded-xl border px-3 py-3 text-center font-bold ${tone}`}>
          <span className="block text-lg">{t(grade)}</span>
          <span className="block text-xs font-normal opacity-80">{i + 1} · {t(`${grade}Hint` as "againHint")}</span>
        </button>
      ))}
    </div>
  );
}
