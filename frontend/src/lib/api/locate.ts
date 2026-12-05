// GET /api/documents/{id}/locate?quote=&page=&section_id= : where a quote sits on a page (bboxes are 0..1 page fractions).
import { API_URL } from "../api";
import { isMockDoc, type BBox } from "./pages";

export type Located = { page: number; bboxes: BBox[]; method?: string };

async function ask(id: string, quote: string, params: Record<string, string>): Promise<Located | null> {
  const q = new URLSearchParams({ quote: quote.slice(0, 500), ...params });
  const started = performance.now();
  try {
    const res = await fetch(`${API_URL}/api/documents/${encodeURIComponent(id)}/locate?${q}`);
    console.info(`[zs] locate ${JSON.stringify(params)} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
    if (!res.ok) return null; // 404 = quote not on that page; the caller falls back to fuzzy matching
    const body = (await res.json()) as { page?: number; bboxes?: BBox[]; method?: string };
    return body.bboxes?.length && body.page ? { page: body.page, bboxes: body.bboxes, method: body.method } : null;
  } catch (e) {
    console.warn("[zs] locate unreachable", e);
    return null;
  }
}

/** Exact page first; if the cited page does not contain the quote, search the cited section. null = not found. */
export async function locateQuote(id: string, quote: string, opts: { page?: number; sectionId?: string }): Promise<Located | null> {
  if (isMockDoc(id) || quote.trim().length < 3) return null;
  if (opts.page) {
    const hit = await ask(id, quote, { page: String(opts.page) });
    if (hit) return hit;
  }
  return opts.sectionId ? ask(id, quote, { section_id: opts.sectionId }) : null;
}
