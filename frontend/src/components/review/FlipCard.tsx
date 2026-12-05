"use client";

import type { ReviewCard } from "@/lib/api/review";
import { mediaUrl } from "@/lib/api";
import { useReviewT } from "./strings";

const KIND = { concept: "kindConcept", quiz: "kindQuiz", panel: "kindPanel" } as const;

/** Question side, then the answer revealed below it. Self-graded, so nothing is checked here. */
export default function FlipCard({ card, flipped, onFlip }: { card: ReviewCard; flipped: boolean; onFlip: () => void }) {
  const t = useReviewT();
  return (
    <article className="card quiz-pop p-6 sm:p-8" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2 text-sm font-bold">
        <span className="rounded-full bg-sky px-3 py-1 text-brand">{t(KIND[card.kind])}</span>
        {card.is_new && <span className="rounded-full bg-amber-100 px-3 py-1 text-amber-900">{t("isNew")}</span>}
        <span className="text-muted">{card.concept}</span>
      </div>
      <section aria-label={t("front")} className="mt-5">
        {card.front.image_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(card.front.image_url)} alt={card.front.alt ?? ""} className="mb-4 max-h-72 w-full rounded-lg border border-line object-contain" />
        )}
        <p className="text-xl font-bold leading-snug">{card.front.text}</p>
        {card.front.options && card.front.options.length > 0 && (
          <ul aria-label={t("options")} className="mt-3 grid gap-2">
            {card.front.options.map((o, i) => (
              <li key={i} className="rounded-lg border border-line bg-soft px-3 py-2">{o}</li>
            ))}
          </ul>
        )}
      </section>
      {flipped ? (
        <section aria-label={t("back")} className="quiz-pop mt-6 border-t border-line pt-5">
          <p className="text-lg leading-relaxed">{card.back.text}</p>
          {card.back.explanation && <p className="mt-2 text-muted">{card.back.explanation}</p>}
          {card.back.source && <p className="mt-2 text-sm font-bold text-brand">{t("source")}: {card.back.source}</p>}
        </section>
      ) : (
        <button type="button" onClick={onFlip} className="btn btn-primary mt-6 w-full">
          {t("flip")}
        </button>
      )}
    </article>
  );
}
