import type { PageBlock } from "@/lib/api/pages";

const tokens = (s: string) => s.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];

/** Indices of blocks that fuzzily contain `quote` (word overlap; tolerant to hyphenation, OCR noise, paraphrase). */
export function matchBlocks(blocks: PageBlock[], quote: string): number[] {
  const q = new Set(tokens(quote));
  if (!q.size) return [];
  const scored = blocks.map((b, i) => {
    const bt = tokens(b.text);
    const bs = new Set(bt);
    let hit = 0;
    q.forEach((w) => bs.has(w) && hit++);
    return { i, f: hit / q.size, r: bs.size ? hit / bs.size : 0, n: bs.size };
  });
  const good = scored.filter((s) => s.f >= 0.5 || (s.r >= 0.8 && s.n >= 3));
  if (good.length) return good.map((s) => s.i);
  const best = scored.reduce((a, b) => (b.f > a.f ? b : a), { i: -1, f: 0, r: 0, n: 0 });
  return best.f >= 0.25 ? [best.i] : [];
}
