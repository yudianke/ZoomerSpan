"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  isSampleData, listDocumentOptions, pageHref, safeSnippet, searchKnowledge, sectionHref,
  type DocumentOption, type SearchMode, type SearchResult, type SearchType,
} from "@/lib/api/knowledge";
import ConceptLink from "./ConceptLink";
import Highlight from "./Highlight";

const DEBOUNCE_MS = 250;
const SUGGESTIONS = ["energy", "kinetic", "power", "renewable"];

export default function SearchView() {
  const sp = useSearchParams();
  const initialQ = sp.get("q") ?? "";
  const initialDoc = sp.get("document_id") ?? "";
  const initialType = sp.get("type") ?? "";
  const [q, setQ] = useState(initialQ);
  const [doc, setDoc] = useState(initialDoc);
  const [type, setType] = useState<"" | SearchType>(initialType === "chunk" || initialType === "concept" ? initialType : "");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<SearchMode | null>(null);
  const [docs, setDocs] = useState<DocumentOption[]>([]);
  const [error, setError] = useState("");
  const reqId = useRef(0);

  useEffect(() => {
    listDocumentOptions().then(setDocs).catch((e) => console.warn("[zs] document list failed", e));
  }, []);
  const query = q.trim();

  useEffect(() => {
    const query = q.trim();
    const url = new URL(window.location.href);
    for (const [k, v] of [["q", query], ["document_id", doc], ["type", type]]) {
      if (v) url.searchParams.set(k, v);
      else url.searchParams.delete(k);
    }
    window.history.replaceState(null, "", url);
    if (!query) return;
    const id = ++reqId.current;
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setBusy(true);
      console.info("[zs] search", { q: query, doc, type });
      try {
        const r = await searchKnowledge(query, { documentId: doc || undefined, type: type || undefined, signal: ctrl.signal });
        if (id !== reqId.current) return;
        setResults(r.results);
        setMode(r.mode);
        setError("");
      } catch (e) {
        if (id !== reqId.current || (e instanceof DOMException && e.name === "AbortError")) return;
        console.error("[zs] search failed", e);
        setError(e instanceof Error ? e.message : "Search failed.");
      } finally {
        if (id === reqId.current) setBusy(false);
      }
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [q, doc, type]);

  return (
    <div>
      <h1 className="text-3xl font-extrabold text-navy">Search the textbook</h1>
      <p className="mt-1 text-muted">Find passages and concepts, then jump to the original page or the comic for that section.</p>

      <div className="mt-5">
        <input
          autoFocus
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search a term, e.g. kinetic energy"
          aria-label="Search"
          className="w-full rounded-lg border border-line px-4 py-3 text-lg outline-none focus:border-brand focus:ring-2 focus:ring-brand/20"
        />
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <div role="group" aria-label="Result type" className="flex overflow-hidden rounded-lg border border-line">
            {([["", "All"], ["chunk", "Passages"], ["concept", "Concepts"]] as const).map(([v, label]) => (
              <button
                key={v}
                type="button"
                aria-pressed={type === v}
                onClick={() => setType(v)}
                className={`px-3 py-1.5 font-semibold ${type === v ? "bg-brand text-white" : "bg-white text-brand hover:bg-sky"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <select value={doc} onChange={(e) => setDoc(e.target.value)} aria-label="Document" className="rounded-lg border border-line bg-white px-3 py-1.5">
            <option value="">All documents</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>{d.title}</option>
            ))}
          </select>
          {(doc || docs[0]) && (
            <Link href={`/graph/${encodeURIComponent(doc || docs[0].id)}`} className="font-semibold text-brand hover:underline">Concept map</Link>
          )}
          {busy && query && <span className="text-muted" role="status">Searching...</span>}
          {mode && !isSampleData() && (
            <span className="ml-auto rounded-full bg-soft px-2.5 py-1 text-xs text-muted" title={mode === "hybrid" ? "Keyword + semantic search" : "Keyword search (no embeddings configured)"}>
              {mode === "hybrid" ? "Hybrid search" : "Keyword search"}
            </span>
          )}
          {isSampleData() && <span className="ml-auto rounded-full bg-soft px-2.5 py-1 text-xs text-muted">Sample data</span>}
        </div>
      </div>

      <div className="mt-6" aria-live="polite">
        {query && error && <p className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
        {!query && (
          <div className="card p-6 text-muted">
            Try:{" "}
            {SUGGESTIONS.map((s) => (
              <button key={s} type="button" onClick={() => setQ(s)} className="mr-2 rounded-full border border-line bg-sky px-3 py-1 font-semibold text-brand hover:bg-white">
                {s}
              </button>
            ))}
          </div>
        )}
        {query && results && !results.length && !busy && (
          <p className="card p-6 text-muted">No results for &ldquo;{query}&rdquo;. Try a shorter or different term.</p>
        )}
        {query && results && results.length > 0 && (
          <>
            <p className="mb-3 text-sm text-muted">{results.length} result{results.length === 1 ? "" : "s"}</p>
            <ul className="space-y-3">
              {results.map((r) => (
                <ResultCard key={`${r.type}:${r.id}`} r={r} query={query} />
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}

function ResultCard({ r, query }: { r: SearchResult; query: string }) {
  const where = [r.section_id && `Section ${r.section_id}`, r.page != null && `Page ${r.page}`].filter(Boolean).join(" · ");
  return (
    <li className="card p-4 transition-shadow hover:shadow-md">
      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
        <span className={`rounded-full px-2 py-0.5 ${r.type === "concept" ? "bg-brand text-white" : "bg-soft text-muted"}`}>
          {r.type === "concept" ? "Concept" : "Passage"}
        </span>
        {where && <span className="font-semibold normal-case tracking-normal text-muted">{where}</span>}
      </div>
      <h2 className="mt-1.5 text-xl font-bold">
        <Link
          href={pageHref(r.document_id, r.page, query)}
          onClick={() => console.info("[zs] search result click", r.type, r.id, r.page)}
          className="text-brand hover:underline"
        >
          <Highlight text={r.title} query={query} />
        </Link>
      </h2>
      {/* eslint-disable-next-line react/no-danger -- safeSnippet escapes everything except bare <mark> (docs/security-review.md SEC-06) */}
      <p className="mt-1 text-ink/80 [&_mark]:rounded [&_mark]:bg-yellow-200 [&_mark]:px-0.5" dangerouslySetInnerHTML={{ __html: safeSnippet(r.snippet_html) }} />
      {r.type === "chunk" && r.concepts && r.concepts.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {r.concepts.slice(0, 6).map((c) => (
            <ConceptLink key={c.id} id={c.id} name={c.name} />
          ))}
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-4 text-sm font-semibold">
        <Link href={pageHref(r.document_id, r.page, query)} className="text-brand hover:underline">Original page</Link>
        {r.section_id && <Link href={sectionHref(r.document_id, r.section_id)} className="text-brand hover:underline">Read as comic</Link>}
        {r.type === "concept" && <Link href={`/wiki/${encodeURIComponent(r.concept_id ?? r.id)}`} className="text-brand hover:underline">Concept wiki</Link>}
      </div>
    </li>
  );
}
