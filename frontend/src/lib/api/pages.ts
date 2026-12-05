// Document pages API client (zs-page-reader). Contract:
//   GET /api/documents/{id}                      -> DocumentMeta
//   GET /api/documents/{id}/pages/{n}            -> PageData
//   GET /api/documents/{id}/pages/{n}/image?scale= -> PNG
// Ids starting with "mock" (or NEXT_PUBLIC_ZS_MOCK_PAGES=1) are served from /public/mock/pages.
import { API_URL, resolveApiUrl } from "../api";

/** [x0, y0, x1, y1], fractions (0..1) of page width/height, origin top-left. Absolute units are
 *  also accepted when the page reports width/height (see toFractionBox). */
export type BBox = [number, number, number, number];
export type PageBlock = { type: "heading" | "paragraph" | "caption"; text: string; bbox: BBox };
export type PageFigure = { id: string; bbox: BBox; caption?: string; url?: string; page?: number };
export type PageReference = { text: string; target_figure_id: string | null; label?: string };
export type PageData = {
  page: number;
  width?: number;
  height?: number;
  blocks: PageBlock[];
  figures: PageFigure[];
  references: PageReference[];
};
export type DocumentMeta = { id: string; title: string; page_count: number; sections?: unknown[]; figures?: PageFigure[] };

const MOCK_ALL = process.env.NEXT_PUBLIC_ZS_MOCK_PAGES === "1";
const MOCK_FIXTURES = 6;
const MOCK_PAGE_COUNT = 240;

export const isMockDoc = (id: string) => MOCK_ALL || id.startsWith("mock");

export class HttpError extends Error {
  constructor(label: string, readonly status: number) {
    super(`${label} failed (${status})`);
  }
}

async function getJson<T>(url: string, label: string): Promise<T> {
  const started = performance.now();
  const res = await fetch(url);
  console.info(`[zs] pages ${label} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  if (!res.ok) throw new HttpError(label, res.status);
  return (await res.json()) as T;
}

let fixtures: Promise<PageData[]> | null = null;
const loadFixtures = () => (fixtures ??= getJson<PageData[]>("/mock/pages/pages.json", "mock fixtures"));

export async function getDocument(id: string): Promise<DocumentMeta> {
  if (isMockDoc(id)) return { id, title: "Biology Foundations (mock)", page_count: MOCK_PAGE_COUNT, sections: [] };
  return getJson<DocumentMeta>(`${API_URL}/api/documents/${encodeURIComponent(id)}`, `document ${id}`);
}

export async function getPage(id: string, n: number): Promise<PageData> {
  if (isMockDoc(id)) {
    const all = await loadFixtures();
    const f = all[(n - 1) % MOCK_FIXTURES];
    return { ...f, page: n, figures: f.figures.map((g) => ({ ...g, page: n })) };
  }
  return getJson<PageData>(`${API_URL}/api/documents/${encodeURIComponent(id)}/pages/${n}`, `page ${n}`);
}

export function pageImageUrl(id: string, n: number, scale = 1): string {
  if (isMockDoc(id)) return `/mock/pages/${((n - 1) % MOCK_FIXTURES) + 1}.png`;
  return `${API_URL}/api/documents/${encodeURIComponent(id)}/pages/${n}/image?scale=${scale}`;
}

export function figureImageUrl(id: string, url: string | undefined): string | undefined {
  if (!url) return undefined;
  if (isMockDoc(id) || /^https?:/.test(url)) return url;
  return resolveApiUrl(url);
}

/** Normalise a bbox to fractions of the page, whatever unit the backend used. */
export function toFractionBox(b: BBox, page?: { width?: number; height?: number }): BBox {
  const abs = b.some((v) => v > 1.0001);
  if (!abs) return b;
  const w = page?.width || 612;
  const h = page?.height || 792;
  return [b[0] / w, b[1] / h, b[2] / w, b[3] / h];
}

let locateBroken = false; // set after the first failure so a backend without /locate is not hammered

/** Ask the backend where `quote` sits on `page`. Returns null when unsupported or not found. */
export async function locate(id: string, page: number, quote: string): Promise<BBox[] | null> {
  if (isMockDoc(id) || locateBroken || !quote.trim()) return null;
  try {
    const q = new URLSearchParams({ page: String(page), quote: quote.slice(0, 500) });
    const res = await getJson<{ page?: number; bboxes?: BBox[] }>(
      `${API_URL}/api/documents/${encodeURIComponent(id)}/locate?${q}`,
      `locate p${page}`,
    );
    return res.bboxes?.length ? res.bboxes : null;
  } catch (e) {
    // 4xx (e.g. 404 "quote not found") only concerns this quote; network errors and 5xx mean the endpoint is down.
    const clientError = e instanceof HttpError && e.status >= 400 && e.status < 500;
    if (!clientError) locateBroken = true;
    console.warn(`[zs] page-reader locate ${clientError ? "found nothing" : "unavailable"}, using client-side fuzzy match`, e);
    return null;
  }
}
