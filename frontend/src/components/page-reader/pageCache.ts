import { getDocument, getPage, pageImageUrl, type DocumentMeta, type PageData, type PageFigure } from "@/lib/api/pages";

// Module-level caches: in-flight promises are shared, so prefetch + view never double fetch.
const MAX = 80;
const pages = new Map<string, Promise<PageData>>();
const loaded = new Map<string, PageData>();
const docs = new Map<string, Promise<DocumentMeta>>();
const imgs = new Set<string>();

export function loadDoc(id: string): Promise<DocumentMeta> {
  let p = docs.get(id);
  if (!p) {
    p = getDocument(id);
    p.catch(() => docs.delete(id));
    docs.set(id, p);
  }
  return p;
}

export function loadPage(id: string, n: number): Promise<PageData> {
  const key = `${id}:${n}`;
  let p = pages.get(key);
  if (!p) {
    p = getPage(id, n).then((d) => {
      loaded.set(key, d);
      return d;
    });
    p.catch(() => pages.delete(key));
    pages.set(key, p);
    if (pages.size > MAX) {
      const oldest = pages.keys().next().value as string;
      pages.delete(oldest);
      loaded.delete(oldest);
    }
  }
  return p;
}

export const peekPage = (id: string, n: number) => loaded.get(`${id}:${n}`);

export function prefetchImage(url: string) {
  if (imgs.has(url) || typeof window === "undefined") return;
  imgs.add(url);
  const im = new Image();
  im.decoding = "async";
  im.src = url;
}

/** Warm JSON + image for pages around `n` (nearest first). */
export function prefetchAround(id: string, n: number, count: number, scale: number) {
  for (const d of [1, -1, 2]) {
    const m = n + d;
    if (m < 1 || m > count) continue;
    loadPage(id, m).catch(() => {});
    prefetchImage(pageImageUrl(id, m, scale));
  }
  console.info(`[zs] page-reader prefetch around ${n} (scale ${scale})`);
}

/** Find the page holding figure `figId`: current page, cached pages, then scan outward. */
export async function findFigure(id: string, figId: string, from: number, count: number, known?: PageFigure[], limit = 40) {
  // The document payload lists every figure with its page; fall back to scanning pages around `from`.
  const listed = known?.find((f) => f.id === figId && f.page);
  if (listed?.page) return { page: listed.page, figure: listed };
  for (let d = 0; d <= limit; d++) {
    for (const m of d === 0 ? [from] : [from + d, from - d]) {
      if (m < 1 || m > count) continue;
      try {
        const data = await loadPage(id, m);
        const fig = data.figures.find((f) => f.id === figId);
        if (fig) return { page: m, figure: fig };
      } catch {
        /* skip pages that fail */
      }
    }
  }
  return null;
}

/** Search text across pages starting after `from`, wrapping around; returns first page with a match. */
export async function searchPages(id: string, q: string, from: number, count: number, dir: 1 | -1, signal: { cancelled: boolean }) {
  const needle = q.toLowerCase();
  for (let i = 1; i <= count; i++) {
    if (signal.cancelled) return null;
    const m = ((((from - 1 + dir * i) % count) + count) % count) + 1;
    try {
      const data = await loadPage(id, m);
      if (data.blocks.some((b) => b.text.toLowerCase().includes(needle))) return m;
    } catch {
      /* skip */
    }
  }
  return null;
}
