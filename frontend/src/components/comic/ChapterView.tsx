"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import type { Citation } from "@/components/page-reader";
import { mediaUrl } from "@/lib/api";
import type { Chapter, Mastery, Panel } from "@/lib/types";

const VALIDATION = {
  passed: { text: "Fact check passed", style: "bg-green-100 text-green-900" },
  failed: { text: "Fact check failed", style: "bg-red-100 text-red-900" },
  not_run: { text: "Fact check not run", style: "bg-amber-100 text-amber-900" },
};

/** Concept list; every concept links back to its source page in the original. */
export function Concepts({ chapter, mastery, docId, onSource }: { chapter: Chapter; mastery: Mastery; docId: string; onSource?: (c: Citation) => void }) {
  const debug = useSearchParams().get("debug") === "1"; // generation labels are for developers
  const mastered = chapter.concepts.filter((c) => mastery[c.id] === 1).length;
  const check = VALIDATION[chapter.validation.status];
  return (
    <section aria-label="Concepts" className="card p-5 text-ink">
      {debug && <div className="flex flex-wrap gap-2 text-xs font-bold">
        <span className={`rounded-full px-3 py-0.5 ${check.style}`}>{check.text}</span>
        <span className="rounded-full border border-line px-3 py-0.5">Story: {chapter.generation_mode}</span>
        <span className="rounded-full border border-line px-3 py-0.5">Art: {chapter.visual_mode}</span>
      </div>}
      <h2 className="mt-3 text-2xl font-bold">What you learned</h2>
      <p className="mt-1 text-sm font-bold">Mastered {mastered} of {chapter.concepts.length}</p>
      <progress className="w-full accent-brand" value={mastered} max={chapter.concepts.length} />
      {chapter.concepts.map((concept) => (
        <details key={concept.id} className="mt-2 border-t border-line pt-2">
          <summary className="cursor-pointer font-bold">
            {concept.name}
            {mastery[concept.id] !== undefined && <span className="ml-2 text-sm">{mastery[concept.id] ? "✅ got it" : "🔁 review"}</span>}
          </summary>
          <p className="mt-1">{concept.explanation}</p>
          <blockquote className="mt-1 border-l-4 border-brand pl-3 text-sm italic">“{concept.source_excerpt}”</blockquote>
          {onSource ? (
            <button type="button" onClick={() => onSource({ page: concept.source_page, quote: concept.source_excerpt, label: concept.name })} className="mt-1 inline-block text-sm font-bold text-brand underline">Open source page {concept.source_page}</button>
          ) : (
            <Link href={`/doc/${docId}/read?page=${concept.source_page}`} className="mt-1 inline-block text-sm font-bold text-brand underline">Open source page {concept.source_page}</Link>
          )}
        </details>
      ))}
    </section>
  );
}

export function PanelCard({ panel, index, chapter, docId, eager, onSource }: { panel: Panel; index: number; chapter: Chapter; docId: string; eager: boolean; onSource?: (c: Citation) => void }) {
  const [broken, setBroken] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const concepts = panel.concept_ids.map((id) => chapter.concepts.find((c) => c.id === id)).filter((c) => !!c);
  return (
    <figure
      id={`panel-${index}`}
      onDoubleClick={() => setZoomed((z) => !z)}
      title="Double-click to zoom"
      className={`card mx-auto overflow-hidden text-ink motion-safe:transition-[max-width] ${zoomed ? "max-w-5xl" : "max-w-2xl"}`}
    >
      {panel.image_url && !broken ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the backend, already web sized
        <img src={mediaUrl(panel.image_url)} alt={panel.alt_text} loading={eager ? "eager" : "lazy"} onError={() => setBroken(true)} className="w-full border-b border-line" />
      ) : (
        <div role="img" aria-label={panel.alt_text} className="flex min-h-48 items-center justify-center border-b border-line bg-linear-to-br from-sky to-line p-6">
          <p className="max-w-sm rounded-lg bg-white px-4 py-2 text-center italic text-muted">{panel.scene}</p>
        </div>
      )}
      <figcaption className="space-y-3 p-4">
        {panel.dialogue.map((line, i) => (
          <p key={i} className={`max-w-[85%] rounded-2xl px-4 py-2 ${i % 2 ? "ml-auto bg-sky" : "bg-soft"}`}>
            <span className="block text-xs font-bold uppercase text-brand">{line.speaker}</span>
            {line.text}
          </p>
        ))}
        <p className="text-xs text-muted">
          {panel.source?.page && (
            <button
              type="button"
              onClick={() => onSource?.({ page: panel.source!.page, quote: panel.source!.quote, label: `p.${panel.source!.page}`, sectionId: panel.source!.section_id })}
              aria-label={`Source of panel ${index + 1}: original page ${panel.source.page}`}
              title={panel.source.quote ?? "Open the source page"}
              className="mr-2 inline-block rounded-full border border-brand px-2.5 py-0.5 font-bold text-brand hover:bg-sky"
            >
              p.{panel.source.page}
            </button>
          )}
          Panel {index + 1}
          {concepts.map((c) => (
            <span key={c.id}> · {c.name} (<button type="button" onClick={() => onSource?.({ page: c.source_page, quote: c.source_excerpt, label: c.name })} className="font-bold text-brand underline">source p.{c.source_page}</button>)</span>
          ))}
        </p>
      </figcaption>
    </figure>
  );
}
