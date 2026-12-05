// Knowledge retrieval client: search, concept wiki, concept graph. Talks to the real backend
// (backend/app/knowledge/api.py). NEXT_PUBLIC_KNOWLEDGE_MOCK=1 serves built-in sample data instead.
import { API_URL } from "../api";
import { mockConcept, mockConcepts, mockGraph, mockSearch } from "./knowledge-mock";

export type SearchType = "chunk" | "concept";
export type SearchMode = "keyword" | "hybrid";

export type SearchResult = {
  type: SearchType;
  id: string;
  document_id: string;
  section_id: string | null;
  page: number | null;
  title: string;
  snippet_html: string;
  score: number;
  /** concept results */
  concept_id?: string;
  name?: string;
  aliases?: string[];
  /** chunk results: concepts mentioned in the passage */
  concepts?: { id: string; name: string }[];
};

export type ConceptSummary = {
  id: string;
  name: string;
  definition: string;
  document_id?: string;
  aliases?: string[];
  page?: number | null;
  section_id?: string | null;
};

/** Canonical relation types (stored source -> target) and the labels seen from a concept's own page. */
export type RelationType = "prerequisite_of" | "part_of" | "example_of" | "contrasts_with" | "related_to";
export type RelationView =
  | "prerequisite" | "unlocks" | "has_part" | "belongs_to" | "has_example" | "exemplifies" | "contrasts_with" | "related_to";

export type Relation = {
  type: string;
  direction: "in" | "out";
  view: string;
  target_id: string;
  target_name: string;
  evidence?: string | null;
  page?: number | null;
  section_id?: string | null;
};

export type Appearance = { document_id: string; section_id: string | null; page: number | null };

export type ConceptDetail = {
  id: string;
  document_id?: string;
  name: string;
  aliases: string[];
  /** Empty when no sentence in the source qualified as a definition. */
  definition: string;
  /** The source sentence the definition is based on, with its page. */
  evidence?: string | null;
  page?: number | null;
  relations: Relation[];
  appearances: Appearance[];
};

export type GraphNode = { id: string; name: string; weight: number };
export type GraphEdge = { source: string; target: string; type: string };
export type ConceptGraphData = { nodes: GraphNode[]; edges: GraphEdge[] };
export type DocumentOption = { id: string; title: string };

const MOCK = process.env.NEXT_PUBLIC_KNOWLEDGE_MOCK === "1";
/** True only when sample data is forced with NEXT_PUBLIC_KNOWLEDGE_MOCK=1. */
export const isSampleData = () => MOCK;

async function getRaw(path: string, signal?: AbortSignal): Promise<Response> {
  const started = performance.now();
  let res: Response;
  try {
    res = await fetch(API_URL + path, { signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    console.error("[zs] knowledge network error", path, e);
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  console.info(`[zs] knowledge ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail ?? `Request failed (${res.status}).`);
  }
  return res;
}
const get = async <T>(path: string, signal?: AbortSignal): Promise<T> => (await getRaw(path, signal)).json() as Promise<T>;
const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function searchKnowledge(
  q: string,
  opts: { documentId?: string; type?: SearchType; signal?: AbortSignal } = {},
): Promise<{ results: SearchResult[]; mode: SearchMode | null }> {
  if (MOCK) {
    await delay(120);
    return { results: mockSearch(q, opts.documentId, opts.type), mode: null };
  }
  // The backend defaults to passages only, so "all" is concepts + passages (concepts first).
  const types: SearchType[] = opts.type ? [opts.type] : ["concept", "chunk"];
  const parts = await Promise.all(
    types.map(async (t) => {
      const p = new URLSearchParams({ q, type: t });
      if (opts.documentId) p.set("document_id", opts.documentId);
      const res = await getRaw(`/api/search?${p}`, opts.signal);
      return { items: (await res.json()) as SearchResult[], mode: res.headers.get("X-Search-Mode") };
    }),
  );
  const mode = parts.map((p) => p.mode).find((m): m is SearchMode => m === "hybrid" || m === "keyword") ?? null;
  return { results: parts.flatMap((p) => p.items), mode };
}

export async function listConcepts(documentId?: string, sectionId?: string): Promise<ConceptSummary[]> {
  if (MOCK) return mockConcepts(documentId);
  const p = new URLSearchParams();
  if (documentId) p.set("document_id", documentId);
  if (sectionId) p.set("section_id", sectionId);
  return get<ConceptSummary[]>(`/api/concepts${p.size ? `?${p}` : ""}`);
}

export async function getConcept(id: string, signal?: AbortSignal): Promise<ConceptDetail> {
  if (MOCK) {
    const c = mockConcept(id);
    if (!c) throw new Error("Concept not found.");
    return c;
  }
  return get<ConceptDetail>(`/api/concepts/${encodeURIComponent(id)}`, signal);
}

export async function getGraph(documentId: string, signal?: AbortSignal): Promise<ConceptGraphData> {
  if (MOCK) return mockGraph(documentId);
  return get<ConceptGraphData>(`/api/documents/${encodeURIComponent(documentId)}/graph`, signal);
}

let docsCache: Promise<DocumentOption[]> | null = null;
/** Documents for filters: GET /api/documents when the backend serves it, else the distinct document_ids of all concepts. */
export function listDocumentOptions(): Promise<DocumentOption[]> {
  if (MOCK) return Promise.resolve([{ id: "energy-demo", title: "Energy & Work (sample)" }, { id: "large-demo", title: "Large textbook (sample, 160 concepts)" }]);
  docsCache ??= (async () => {
    try {
      const docs = await get<{ id: string; title?: string }[]>("/api/documents");
      if (Array.isArray(docs)) return docs.map((d) => ({ id: d.id, title: d.title || d.id }));
    } catch {
      // endpoint not available yet: derive from concepts below
    }
    const ids = [...new Set((await listConcepts()).map((c) => c.document_id).filter((x): x is string => !!x))];
    return ids.map((id) => ({ id, title: id }));
  })();
  docsCache.catch(() => (docsCache = null));
  return docsCache;
}

// ---------- shared helpers ----------

/** Canonical relation types, as used by graph edges. */
export const RELATION_TYPES: { type: RelationType; label: string; color: string }[] = [
  { type: "prerequisite_of", label: "Prerequisite of / Unlocks", color: "#d9480f" },
  { type: "part_of", label: "Part of / Has parts", color: "#0056d2" },
  { type: "example_of", label: "Example of / Examples", color: "#2b8a3e" },
  { type: "contrasts_with", label: "Contrasts with", color: "#c2255c" },
  { type: "related_to", label: "Related to", color: "#7048e8" },
];

/** Wiki groups: the backend's `view` label (relation seen from the concept's own page). */
export const RELATION_VIEWS: { view: RelationView; label: string; type: RelationType }[] = [
  { view: "prerequisite", label: "Prerequisites", type: "prerequisite_of" },
  { view: "unlocks", label: "Unlocks", type: "prerequisite_of" },
  { view: "has_part", label: "Has parts", type: "part_of" },
  { view: "belongs_to", label: "Belongs to", type: "part_of" },
  { view: "has_example", label: "Examples", type: "example_of" },
  { view: "exemplifies", label: "Is an example of", type: "example_of" },
  { view: "contrasts_with", label: "Contrasts with", type: "contrasts_with" },
  { view: "related_to", label: "Related", type: "related_to" },
];

export const typeColor = (type: string) => RELATION_TYPES.find((t) => t.type === type)?.color ?? "#7048e8";

/** Original page (with in-text highlight). */
export const pageHref = (documentId: string, page: number | null, highlight?: string) => {
  const p = new URLSearchParams();
  if (page != null) p.set("page", String(page));
  if (highlight) p.set("highlight", highlight);
  const qs = p.toString();
  return `/doc/${encodeURIComponent(documentId)}/read${qs ? `?${qs}` : ""}`;
};
export const sectionHref = (documentId: string, sectionId: string) =>
  `/doc/${encodeURIComponent(documentId)}/section/${encodeURIComponent(sectionId)}`;

/** Keep only <mark> tags from backend HTML; everything else is escaped. */
export function safeSnippet(html: string): string {
  const escaped = html.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return escaped.replace(/&lt;(\/?)mark&gt;/gi, "<$1mark>");
}

/** Prerequisites to study first, deepest first (depth <= maxDepth). Prerequisite = type prerequisite_of, direction in. */
export async function prerequisiteChain(id: string, maxDepth = 3): Promise<{ id: string; name: string }[]> {
  const order: { id: string; name: string }[] = [];
  const seen = new Set<string>([id]);
  async function visit(cid: string, depth: number) {
    if (depth > maxDepth) return;
    let detail: ConceptDetail;
    try {
      detail = await getConcept(cid);
    } catch (e) {
      console.warn("[zs] prerequisite chain: cannot load", cid, e);
      return;
    }
    for (const r of detail.relations) {
      if (r.type !== "prerequisite_of" || r.direction !== "in" || seen.has(r.target_id)) continue;
      seen.add(r.target_id);
      await visit(r.target_id, depth + 1);
      order.push({ id: r.target_id, name: r.target_name });
    }
  }
  await visit(id, 1);
  console.info("[zs] prerequisite chain", id, order.map((o) => o.name));
  return order;
}

const sectionCache = new Map<string, Promise<ConceptSummary[]>>();
/** Concepts defined or mentioned in a section (GET /api/concepts?document_id=&section_id=), cached. */
export function conceptsInSection(documentId: string, sectionId: string): Promise<ConceptSummary[]> {
  const key = `${documentId}:${sectionId}`;
  let p = sectionCache.get(key);
  if (!p) {
    p = listConcepts(documentId, sectionId);
    p.catch(() => sectionCache.delete(key));
    sectionCache.set(key, p);
  }
  return p;
}
