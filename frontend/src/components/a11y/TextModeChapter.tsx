"use client";

import Link from "next/link";
import { Fragment, useEffect, useId, useMemo, useRef } from "react";
import ReadAloudBar from "./ReadAloudBar";
import { panelPages, panelToSpeech, ROLE_LABEL, type TextChapter, type TextPanel } from "./speech";
import { useReducedMotion } from "./settings";
import { useReadAloud } from "./useReadAloud";
import { stripsOf } from "@/lib/strips";

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Dialogue text with the key terms (panel.emphasis) in bold. */
function Emphasised({ text, terms }: { text: string; terms: string[] }) {
  const list = terms.filter((t) => t.trim());
  if (!list.length) return <>{text}</>;
  const parts = text.split(new RegExp(`(${list.map(escape).join("|")})`, "gi"));
  return <>{parts.map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : <Fragment key={i}>{p}</Fragment>))}</>;
}

/**
 * The comic as text: per panel a scene description, the dialogue and the source page, with read-aloud
 * that highlights the panel being read. Mount it in place of the art; `docId` turns page numbers into links.
 */
export default function TextModeChapter({ chapter, docId }: { chapter: TextChapter; docId?: string }) {
  const ra = useReadAloud();
  const reduce = useReducedMotion();
  const headingId = useId();
  const total = chapter.panels.length;
  const speech = useMemo(() => chapter.panels.map((p, i) => panelToSpeech(p, i, total, chapter.concepts)), [chapter.panels, chapter.concepts, total]);
  // Panels are grouped by 4-koma strip: the heading of a strip sits above its first panel.
  const segmentStart = useMemo(() => {
    const m = new Map<string, string>();
    stripsOf(chapter).forEach((st, n) => m.set(st.panels[0].panel.id, `Strip ${n + 1}${st.title ? `: ${st.title}` : ""}`));
    return m;
  }, [chapter]);

  // Keep the panel being read in view.
  const refs = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => {
    if (ra.index >= 0) refs.current[ra.index]?.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
  }, [ra.index, reduce]);

  return (
    <section aria-labelledby={headingId} className="mx-auto max-w-3xl space-y-4 text-ink" data-a11y-view="text">
      <div className="card p-5">
        {/* tabIndex -1: the view toggle moves focus here after switching. */}
        <h2 id={headingId} tabIndex={-1} data-a11y-focus="text" className="text-2xl font-bold outline-offset-4">Text version: {chapter.title}</h2>
        <p className="mt-1 text-sm text-muted">{total} panels. Each shows the scene, what the characters say and where it comes from in the original.</p>
        <div className="mt-3">
          <ReadAloudBar ra={ra} onPlay={() => ra.play(speech, 0)} label="Read the whole lesson aloud" />
        </div>
      </div>
      <ol className="space-y-4">
        {chapter.panels.map((panel: TextPanel, i) => {
          const active = ra.index === i;
          const pages = panelPages(panel, chapter.concepts);
          const quote = panel.source?.quote;
          const segTitle = segmentStart.get(panel.id);
          return (
            <li key={panel.id}>
              {segTitle && <p className="mb-2 text-sm font-bold uppercase tracking-wide text-brand">{segTitle}</p>}
              <article
                ref={(el) => { refs.current[i] = el; }}
                id={`text-panel-${i}`}
                tabIndex={-1}
                aria-labelledby={`text-panel-${i}-h`}
                aria-current={active ? "true" : undefined}
                data-active={active || undefined}
                className={`card p-5 ${active ? "border-4 border-brand bg-sky" : ""}`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <h3 id={`text-panel-${i}-h`} className="text-lg font-bold">Panel {i + 1} of {total}</h3>
                  {panel.role && <span className="rounded-full border border-line px-2.5 py-0.5 text-xs font-bold">{ROLE_LABEL[panel.role]}</span>}
                  {active && <span className="rounded-full bg-brand px-2.5 py-0.5 text-xs font-bold text-white">Now reading</span>}
                </div>
                <p className="mt-2"><span className="font-bold">Scene: </span>{panel.scene}</p>
                {panel.dialogue.length > 0 && (
                  <ul aria-label={`Dialogue in panel ${i + 1}`} className="mt-3 space-y-2">
                    {panel.dialogue.map((line, j) => (
                      <li key={j}><span className="font-bold">{line.speaker}: </span><Emphasised text={line.text} terms={panel.emphasis ?? []} /></li>
                    ))}
                  </ul>
                )}
                <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                  {pages.length > 0 ? (
                    <span>
                      Source:{" "}
                      {pages.map((p, k) => (
                        <Fragment key={p}>
                          {k > 0 && ", "}
                          {docId ? (
                            <Link href={`/doc/${docId}/read?page=${p}${k === 0 && quote ? `&highlight=${encodeURIComponent(quote.slice(0, 200))}` : ""}`} className="font-bold text-brand underline">page {p}</Link>
                          ) : <span className="font-bold">page {p}</span>}
                        </Fragment>
                      ))}
                    </span>
                  ) : <span>Source page not recorded</span>}
                  {ra.supported && (
                    <button type="button" onClick={() => ra.play(speech, i)} aria-label={`Read aloud from panel ${i + 1}`} className="rounded-md border border-brand px-2 py-0.5 font-bold text-brand hover:bg-sky">Read from here</button>
                  )}
                </p>
                {quote && <blockquote className="mt-2 border-l-4 border-brand pl-3 text-sm italic">“{quote}”</blockquote>}
              </article>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
