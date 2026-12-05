// Knowledge retrieval client: search, concept wiki, concept graph.
// Backend contract (zs-knowledge):
//   GET /api/search?q=&document_id=&type=chunk|concept
//   GET /api/concepts?document_id=
//   GET /api/concepts/{id}
//   GET /api/documents/{id}/graph
// NEXT_PUBLIC_KNOWLEDGE_MOCK: "1" (default) serves built-in mock data, "0" calls the real API.
import { API_URL } from "../api";
import { MOCK_DOCUMENTS, mockConcept, mockConcepts, mockGraph, mockSearch } from "./knowledge-mock";

export type SearchType = "chunk" | "concept";

export type SearchResult = {
  type: SearchType;
  id: string;
  document_id: string;
  section_id: string | null;
  page: number | null;
  title: string;
  snippet_html: string;
  score: number;
};

export type ConceptSummary = { id: string; name: string; definition: string };

export type RelationKind = "prerequisite" | "component" | "example" | "contrast" | "related";

export type Relation = {
  type: string;
  target_id: string;
  target_name: string;
  evidence?: string | null;
  page?: number | null;
};

export type Appearance = { document_id: string; section_id: string | null; page: number | null };

export type ConceptDetail = {
  id: string;
  name: string;
  aliases: string[];
  definition: string;
  relations: Relation[];
  appearances: Appearance[];
};

export type GraphNode = { id: string; name: string; weight: number };
export type GraphEdge = { source: string; target: string; type: string };
export type ConceptGraphData = { nodes: GraphNode[]; edges: GraphEdge[] };

export const USE_MOCK = process.env.NEXT_PUBLIC_KNOWLEDGE_MOCK !== "0";

/** Documents offered in the filter when the backend has no document list endpoint. */
export const KNOWN_DOCUMENTS = MOCK_DOCUMENTS;
export const DEFAULT_DOCUMENT_ID = MOCK_DOCUMENTS[0].id;

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const started = performance.now();
  const res = await fetch(API_URL + path, { signal });
  console.info(`[zs] knowledge ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  if (!res.ok) throw new Error(`Request failed (${res.status}).`);
  return (await res.json()) as T;
}

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function searchKnowledge(
  q: string,
  opts: { documentId?: string; type?: SearchType; signal?: AbortSignal } = {},
): Promise<SearchResult[]> {
  if (USE_MOCK) {
    await delay(120);
    const out = mockSearch(q, opts.documentId, opts.type);
    console.info(`[zs] knowledge mock search "${q}" -> ${out.length}`);
    return out;
  }
  const p = new URLSearchParams({ q });
  if (opts.documentId) p.set("document_id", opts.documentId);
  if (opts.type) p.set("type", opts.type);
  return get<SearchResult[]>(`/api/search?${p}`, opts.signal);
}

export async function listConcepts(documentId?: string): Promise<ConceptSummary[]> {
  if (USE_MOCK) return mockConcepts(documentId);
  return get<ConceptSummary[]>(`/api/concepts${documentId ? `?document_id=${encodeURIComponent(documentId)}` : ""}`);
}

export async function getConcept(id: string, signal?: AbortSignal): Promise<ConceptDetail> {
  if (USE_MOCK) {
    await delay(60);
    const c = mockConcept(id);
    if (!c) throw new Error("Concept not found.");
    return c;
  }
  return get<ConceptDetail>(`/api/concepts/${encodeURIComponent(id)}`, signal);
}

export async function getGraph(documentId: string, signal?: AbortSignal): Promise<ConceptGraphData> {
  if (USE_MOCK) {
    await delay(80);
    return mockGraph(documentId);
  }
  return get<ConceptGraphData>(`/api/documents/${encodeURIComponent(documentId)}/graph`, signal);
}

// ---------- shared helpers ----------

export const RELATION_KINDS: { kind: RelationKind; label: string; color: string }[] = [
  { kind: "prerequisite", label: "Prerequisites", color: "#d9480f" },
  { kind: "component", label: "Components", color: "#0056d2" },
  { kind: "example", label: "Examples", color: "#2b8a3e" },
  { kind: "contrast", label: "Contrasts", color: "#c2255c" },
  { kind: "related", label: "Related", color: "#7048e8" },
];

export function relationKind(type: string): RelationKind {
  const t = type.toLowerCase();
  if (t.includes("prereq") || t.includes("depend") || t.includes("requires")) return "prerequisite";
  if (t.includes("part") || t.includes("compos") || t.includes("compon") || t.includes("contain")) return "component";
  if (t.includes("example") || t.includes("instance")) return "example";
  if (t.includes("contrast") || t.includes("compar") || t.includes("opposite")) return "contrast";
  return "related";
}

export const relationColor = (type: string) =>
  RELATION_KINDS.find((k) => k.kind === relationKind(type))!.color;

/** Link to the original page (with in-page highlight) or the section's comic. */
export const pageHref = (documentId: string, page: number | null, highlight?: string) => {
  const p = new URLSearchParams();
  if (page != null) p.set("page", String(page));
  if (highlight) p.set("highlight", highlight);
  const qs = p.toString();
  return `/doc/${encodeURIComponent(documentId)}${qs ? `?${qs}` : ""}`;
};
export const sectionHref = (documentId: string, sectionId: string) =>
  `/doc/${encodeURIComponent(documentId)}/section/${encodeURIComponent(sectionId)}`;

/** Keep only <mark> tags from backend HTML; everything else is escaped. */
export function safeSnippet(html: string): string {
  const escaped = html.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return escaped.replace(/&lt;(\/?)mark&gt;/gi, "<$1mark>");
}

/** Prerequisites to study first, deepest first (topological-ish, depth <= maxDepth). */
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
    const pres = detail.relations.filter((r) => relationKind(r.type) === "prerequisite");
    for (const r of pres) {
      if (seen.has(r.target_id)) continue;
      seen.add(r.target_id);
      await visit(r.target_id, depth + 1);
      order.push({ id: r.target_id, name: r.target_name });
    }
  }
  await visit(id, 1);
  console.info("[zs] prerequisite chain", id, order.map((o) => o.name));
  return order;
}

// Section -> concepts has no endpoint in the contract yet, so derive it from concept appearances (cached).
const sectionIndex = new Map<string, Promise<Map<string, ConceptSummary[]>>>();
export function conceptsBySection(documentId: string): Promise<Map<string, ConceptSummary[]>> {
  let p = sectionIndex.get(documentId);
  if (!p) {
    p = (async () => {
      const list = (await listConcepts(documentId)).slice(0, 60);
      const details = await Promise.all(list.map((c) => getConcept(c.id).catch(() => null)));
      const bySection = new Map<string, ConceptSummary[]>();
      details.forEach((d, i) => {
        if (!d) return;
        for (const a of d.appearances) {
          if (a.document_id !== documentId || !a.section_id) continue;
          const arr = bySection.get(a.section_id) ?? [];
          if (!arr.some((c) => c.id === list[i].id)) arr.push(list[i]);
          bySection.set(a.section_id, arr);
        }
      });
      console.info("[zs] concept index built", documentId, bySection.size, "sections");
      return bySection;
    })();
    p.catch(() => sectionIndex.delete(documentId));
    sectionIndex.set(documentId, p);
  }
  return p;
}
