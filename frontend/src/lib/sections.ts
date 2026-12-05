import type { Section } from "./types";

/** The deepest section that contains `page` (sections are sorted by page_start, then level). */
export function sectionForPage(sections: Section[], page: number): Section | undefined {
  let lo = 0;
  let hi = sections.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (sections[mid].page_start <= page) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  for (let i = found; i >= 0; i--) {
    if (sections[i].page_end >= page) return sections[i];
    if (found - i > 40) break; // ranges never nest that deeply
  }
  return found >= 0 ? sections[found] : undefined;
}

export const hasChildren = (sections: Section[], i: number) => i + 1 < sections.length && sections[i + 1].level > sections[i].level;

/** Rows visible when the sections in `collapsed` hide their descendants and `query` filters by title. */
export function visibleSections(sections: Section[], collapsed: Set<string>, query: string): number[] {
  const q = query.trim().toLowerCase();
  const rows: number[] = [];
  let hideBelow = Infinity;
  for (let i = 0; i < sections.length; i++) {
    const s = sections[i];
    if (q) {
      if (s.title.toLowerCase().includes(q)) rows.push(i);
      continue;
    }
    if (s.level > hideBelow) continue;
    hideBelow = Infinity;
    rows.push(i);
    if (collapsed.has(s.id) && hasChildren(sections, i)) hideBelow = s.level;
  }
  return rows;
}

export const STATUS_LABEL = { none: "Not generated", generating: "Generating", ready: "Ready", error: "Failed" } as const;
