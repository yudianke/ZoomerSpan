"use client";

import { useState } from "react";
import { mediaUrl } from "@/lib/api";
import type { Chapter, Mastery, Panel } from "@/lib/types";

const VALIDATION = {
  passed: { text: "Fact check passed", style: "bg-green-100 text-green-900" },
  failed: { text: "Fact check failed", style: "bg-red-100 text-red-900" },
  not_run: { text: "Fact check not run", style: "bg-amber-100 text-amber-900" },
};

export default function Reader({ chapter, mastery }: { chapter: Chapter; mastery: Mastery }) {
  const names = Object.fromEntries(chapter.concepts.map((c) => [c.id, c.name]));
  const check = VALIDATION[chapter.validation.status];
  const mastered = chapter.concepts.filter((c) => mastery[c.id] === 1).length;

  return (
    <>
      <header className="rounded-2xl bg-sky p-6">
        <h1 className="text-3xl font-bold sm:text-4xl">{chapter.title}</h1>
        <div className="mt-3 flex flex-wrap gap-2 text-sm font-bold">
          <span className={`rounded-full px-3 py-0.5 ${check.style}`}>{check.text}</span>
          <span className="rounded-full border border-line bg-white px-3 py-0.5">Story: {chapter.generation_mode}</span>
          <span className="rounded-full border border-line bg-white px-3 py-0.5">Art: {chapter.visual_mode}</span>
        </div>
        {chapter.validation.notes.length > 0 && (
          <ul className="mt-2 text-sm">{chapter.validation.notes.map((note) => <li key={note}>{note}</li>)}</ul>
        )}
      </header>

      <section aria-label="Concepts" className="card p-5">
        <h2 className="text-2xl font-bold">What you will learn</h2>
        <p className="mt-1 text-sm font-bold">Mastered {mastered} of {chapter.concepts.length}</p>
        <progress className="w-full accent-brand" value={mastered} max={chapter.concepts.length} />
        {chapter.concepts.map((concept) => (
          <details key={concept.id} className="mt-2 border-t border-line pt-2">
            <summary className="cursor-pointer font-bold">
              {concept.name}
              {mastery[concept.id] !== undefined && (
                <span className="ml-2 text-sm">{mastery[concept.id] ? "✅ got it" : "🔁 review"}</span>
              )}
            </summary>
            <p className="mt-1">{concept.explanation}</p>
            <blockquote className="mt-1 border-l-4 border-brand pl-3 text-sm italic">
              “{concept.source_excerpt}” (source page {concept.source_page})
            </blockquote>
          </details>
        ))}
      </section>

      <section aria-label="Story" className="space-y-6">
        {chapter.panels.map((panel, i) => (
          <PanelView key={`${chapter.chapter_id}-${panel.id}`} panel={panel} index={i} names={names} />
        ))}
      </section>
    </>
  );
}

function PanelView({ panel, index, names }: { panel: Panel; index: number; names: Record<string, string> }) {
  const [broken, setBroken] = useState(false);
  return (
    <figure id={`panel-${panel.id}`} className="card overflow-hidden">
      {panel.image_url && !broken ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the backend, already web sized
        <img
          src={mediaUrl(panel.image_url)}
          alt={panel.alt_text}
          loading={index ? "lazy" : "eager"}
          onError={() => setBroken(true)}
          className="w-full border-b border-line"
        />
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
        <p className="text-xs text-muted">Panel {index + 1} · {panel.concept_ids.map((id) => names[id] ?? id).join(", ")}</p>
      </figcaption>
    </figure>
  );
}
