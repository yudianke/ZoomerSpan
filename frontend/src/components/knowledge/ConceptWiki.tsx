"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  RELATION_VIEWS, getConcept, isSampleData, pageHref, prerequisiteChain, sectionHref, typeColor,
  type ConceptDetail,
} from "@/lib/api/knowledge";

export default function ConceptWiki({ conceptId }: { conceptId: string }) {
  const [concept, setConcept] = useState<ConceptDetail | null>(null);
  const [chain, setChain] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    console.info("[zs] wiki open", conceptId);
    getConcept(conceptId)
      .then((c) => live && setConcept(c))
      .catch((e) => {
        console.error("[zs] wiki load failed", conceptId, e);
        if (live) setError(e instanceof Error ? e.message : "Could not load concept.");
      });
    prerequisiteChain(conceptId).then((c) => live && setChain(c));
    return () => {
      live = false;
    };
  }, [conceptId]);

  if (error)
    return (
      <div className="card p-6">
        <p className="text-red-700">{error}</p>
        <Link href="/search" className="btn btn-outline mt-4">Back to search</Link>
      </div>
    );
  if (!concept) return <p className="text-muted" role="status">Loading concept...</p>;

  const known = new Set<string>(RELATION_VIEWS.map((v) => v.view));
  const grouped = RELATION_VIEWS.map((v) => ({
    key: v.view,
    label: v.label,
    color: typeColor(v.type),
    // unknown views from a newer backend fall into "Related"
    items: concept.relations.filter((r) => (known.has(r.view) ? r.view : "related_to") === v.view),
  })).filter((g) => g.items.length);
  const firstDoc = concept.appearances[0]?.document_id;

  return (
    <article>
      <nav className="mb-4 text-sm text-muted"><Link href="/search" className="hover:text-brand">Search</Link> / Concept</nav>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-4xl font-extrabold text-navy">{concept.name}</h1>
        {isSampleData() && <span className="rounded-full bg-soft px-2.5 py-1 text-xs text-muted">Sample data</span>}
      </div>
      {concept.aliases.length > 0 && (
        <p className="mt-2 text-muted">Also known as: {concept.aliases.join(", ")}</p>
      )}

      {chain.length > 0 && (
        <section className="mt-6 rounded-xl border border-orange-200 bg-orange-50 p-4" aria-label="Study these first">
          <h2 className="font-bold text-orange-900">Study these first</h2>
          <ol className="mt-2 flex flex-wrap items-center gap-2">
            {chain.map((c, i) => (
              <li key={c.id} className="flex items-center gap-2">
                <Link href={`/wiki/${encodeURIComponent(c.id)}`} className="rounded-full border border-orange-300 bg-white px-3 py-1 font-semibold text-orange-900 hover:underline">
                  {i + 1}. {c.name}
                </Link>
                <span aria-hidden className="text-orange-400">→</span>
              </li>
            ))}
            <li className="rounded-full bg-orange-900 px-3 py-1 font-semibold text-white">{concept.name}</li>
          </ol>
        </section>
      )}

      {concept.definition?.trim() && (
        <section className="card mt-6 p-5">
          <h2 className="text-sm font-bold uppercase tracking-wide text-muted">Definition</h2>
          <p className="mt-2 text-lg leading-relaxed">{concept.definition}</p>
          {concept.evidence?.trim() && (
            <p className="mt-2 text-sm text-muted">
              &ldquo;{concept.evidence}&rdquo;
              {concept.page != null && (concept.document_id ?? firstDoc) && (
                <Link href={pageHref((concept.document_id ?? firstDoc)!, concept.page, concept.name)} className="ml-2 font-semibold text-brand hover:underline">p.{concept.page}</Link>
              )}
            </p>
          )}
        </section>
      )}

      {grouped.length > 0 && (
        <section className="mt-8">
          <h2 className="text-2xl font-bold text-navy">Relationships</h2>
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            {grouped.map((g) => (
              <div key={g.key} className="card p-4" style={{ borderTop: `4px solid ${g.color}` }}>
                <h3 className="font-bold" style={{ color: g.color }}>{g.label}</h3>
                <ul className="mt-2 space-y-2">
                  {g.items.map((r) => (
                    <li key={`${r.view}:${r.target_id}`}>
                      <Link href={`/wiki/${encodeURIComponent(r.target_id)}`} className="font-semibold text-brand hover:underline">{r.target_name}</Link>
                      {r.page != null && (concept.document_id ?? firstDoc) && (
                        <Link href={pageHref((concept.document_id ?? firstDoc)!, r.page, r.target_name)} className="ml-2 text-xs text-muted hover:underline">p.{r.page}</Link>
                      )}
                      {r.evidence && <p className="text-sm text-muted">&ldquo;{r.evidence}&rdquo;</p>}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="mt-8">
        <h2 className="text-2xl font-bold text-navy">Where it appears</h2>
        {concept.appearances.length === 0 ? (
          <p className="mt-2 text-muted">No locations recorded.</p>
        ) : (
          <ul className="card mt-3 divide-y divide-line">
            {concept.appearances.map((a, i) => (
              <li key={i} className="flex flex-wrap items-center gap-x-4 gap-y-1 p-3">
                <span className="font-semibold">{a.section_id ? `Section ${a.section_id}` : "Document"}{a.page != null ? ` · Page ${a.page}` : ""}</span>
                <span className="ml-auto flex gap-4 text-sm font-semibold">
                  <Link href={pageHref(a.document_id, a.page, concept.name)} className="text-brand hover:underline">Original page</Link>
                  {a.section_id && <Link href={sectionHref(a.document_id, a.section_id)} className="text-brand hover:underline">Read as comic</Link>}
                </span>
              </li>
            ))}
          </ul>
        )}
        {firstDoc && <Link href={`/graph/${encodeURIComponent(firstDoc)}?focus=${encodeURIComponent(concept.id)}`} className="btn btn-outline mt-4">See in concept map</Link>}
      </section>
    </article>
  );
}
