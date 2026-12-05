"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, useState } from "react";
import type { Citation } from "@/components/page-reader";
import { mediaUrl } from "@/lib/api";
import type { Chapter, Mastery, Panel } from "@/lib/types";

const VALIDATION = {
  passed: { text: "Fact check passed", style: "bg-green-100 text-green-900" },
  warnings: { text: "Fact check: some panels simplified", style: "bg-amber-100 text-amber-900" },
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

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Dialogue text with the panel's key terms in bold. */
function Emphasised({ text, terms }: { text: string; terms: string[] }) {
  const list = terms.filter((t) => t.trim());
  if (!list.length) return <>{text}</>;
  return <>{text.split(new RegExp(`(${list.map(escapeRe).join("|")})`, "gi")).map((p, i) => (i % 2 ? <strong key={i} className="bg-[#fff3b0]">{p}</strong> : <Fragment key={i}>{p}</Fragment>))}</>;
}

/** One cell of a 4-koma strip: an equal 4:3 box with the picture, speech bubbles on top and the source tag in the corner. */
export function PanelCard({ panel, index, chapter, eager, onSource }: { panel: Panel; index: number; chapter: Chapter; docId?: string; eager: boolean; onSource?: (c: Citation) => void }) {
  const [broken, setBroken] = useState(false);
  const debug = useSearchParams().get("debug") === "1";
  const sourcePage = panel.source?.page ?? chapter.concepts.find((c) => panel.concept_ids.includes(c.id))?.source_page;
  const issues = panel.issues ?? [];
  const flag = debug && issues.length > 0 && (
    <span title={issues.join("\n")} className="absolute bottom-1 left-1 z-10 rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white">⚠ {issues.length}</span>
  );
  if (panel.quote_only) {
    // Dialogue could not be verified against the textbook: show the excerpt itself, not a character speaking.
    const quote = panel.source?.quote ?? panel.dialogue.map((l) => l.text).join(" ");
    const open = () => sourcePage && onSource?.({ page: sourcePage, quote: panel.source?.quote ?? quote, label: `p.${sourcePage}`, sectionId: panel.source?.section_id });
    return (
      <figure id={`panel-${index}`} className="relative aspect-4/3 overflow-hidden bg-[#fffdf5] text-ink">
        <button type="button" onClick={open} disabled={!sourcePage} aria-label={`Textbook excerpt${sourcePage ? `, page ${sourcePage}. Open the source page` : ""}`} className="absolute inset-0 flex flex-col items-start justify-center gap-2 border-l-8 border-[#ffe066] p-5 text-left hover:bg-[#fff8d6] disabled:cursor-default">
          <span className="rounded bg-ink px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wide text-white">Textbook excerpt{sourcePage ? ` · p.${sourcePage}` : ""}</span>
          <blockquote className="max-h-[70%] overflow-y-auto font-serif text-[15px] leading-snug">&ldquo;{quote}&rdquo;</blockquote>
          {sourcePage ? <span className="text-xs font-bold text-brand underline">Open page {sourcePage}</span> : null}
        </button>
        {flag}
      </figure>
    );
  }
  return (
    <figure id={`panel-${index}`} className="relative aspect-4/3 overflow-hidden bg-white text-ink">
      {flag}
      {panel.image_url && !broken ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the backend, already web sized
        <img src={mediaUrl(panel.image_url)} alt={panel.alt_text} loading={eager ? "eager" : "lazy"} onError={() => setBroken(true)} className="absolute inset-0 size-full object-cover" />
      ) : (
        <div role="img" aria-label={panel.alt_text} className="absolute inset-0 flex items-start justify-center bg-linear-to-br from-sky to-line p-3 pt-6">
          <p className="max-w-xs rounded-lg bg-white/90 px-3 py-1.5 text-center text-xs italic text-muted">{panel.scene}</p>
        </div>
      )}
      {sourcePage ? (
        <button
          type="button"
          onClick={() => onSource?.({ page: sourcePage, quote: panel.source?.quote, label: `p.${sourcePage}`, sectionId: panel.source?.section_id })}
          aria-label={`Source of panel ${index + 1}: original page ${sourcePage}`}
          title={panel.source?.quote ?? "Open the source page"}
          className="absolute right-2 top-2 rounded-md border-2 border-[#14161f] bg-[#ffe066] px-2 py-0.5 text-xs font-extrabold shadow-[2px_2px_0_#14161f] hover:brightness-95"
        >
          p.{sourcePage}
        </button>
      ) : null}
      <figcaption className="absolute inset-x-2 bottom-2 flex max-h-[68%] flex-col gap-1 overflow-y-auto">
        <span className="sr-only">Panel {index + 1}</span>
        {panel.dialogue.map((line, i) => (
          <p key={i} className={`max-w-[88%] rounded-2xl border-2 border-[#14161f] bg-white px-3 py-1 text-[13px] leading-snug shadow-[2px_2px_0_#14161f] ${i % 2 ? "self-end" : "self-start"}`}>
            <span className="block text-[10px] font-extrabold uppercase text-brand">{line.speaker}</span>
            <Emphasised text={line.text} terms={panel.emphasis ?? []} />
          </p>
        ))}
      </figcaption>
    </figure>
  );
}
