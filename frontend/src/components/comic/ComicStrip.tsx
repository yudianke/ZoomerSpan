"use client";

import type { Citation } from "@/components/page-reader";
import { useT } from "@/i18n/useI18n";
import type { StripView } from "@/lib/strips";
import type { Chapter, Panel } from "@/lib/types";
import { PanelCard } from "./ChapterView";

/**
 * One 4-koma strip: a small title, up to four equal 4:3 cells stacked vertically with thin white gutters,
 * and the concepts the strip teaches (each opens its source page beside the comic).
 */
export default function ComicStrip({ strip, number, chapter, eager, onSource }: {
  strip: StripView<Panel>; number: number; chapter: Chapter; eager: boolean; onSource: (c: Citation) => void;
}) {
  const t = useT();
  const concepts = strip.conceptIds.map((id) => chapter.concepts.find((c) => c.id === id)).filter((c) => !!c);
  return (
    <section id={`strip-${number}`} data-page={number} aria-label={strip.title || t("reader.stripTitle", { n: number + 1 })} className="mx-auto w-full max-w-md">
      <header className="mb-2 flex items-baseline gap-2 px-1 text-ink">
        <span className="rounded bg-ink px-2 py-0.5 text-xs font-bold text-white">{number + 1}</span>
        <h2 className="min-w-0 flex-1 truncate font-bold" tabIndex={-1} data-a11y-focus="strip">{strip.title || t("reader.stripTitle", { n: number + 1 })}</h2>
      </header>
      <div className="flex flex-col gap-[3px] overflow-hidden border-[3px] border-[#14161f] bg-white shadow-[6px_6px_0_#14161f]">
        {strip.panels.map(({ panel, index }) => (
          <PanelCard key={panel.id} panel={panel} index={index} chapter={chapter} eager={eager && index < 2} onSource={onSource} />
        ))}
      </div>
      {concepts.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-2 px-1" aria-label={t("reader.stripConcepts")}>
          {concepts.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => onSource({ page: c.source_page, quote: c.source_excerpt, label: c.name })} className="rounded-full border-2 border-[#14161f] bg-white px-2.5 py-0.5 text-xs font-bold text-ink hover:bg-sky">{c.name} · p.{c.source_page}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
