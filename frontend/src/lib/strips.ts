import type { Strip } from "./types";

export const STRIP_SIZE = 4;
export type StripView<P extends { id: string; concept_ids: string[] } = { id: string; concept_ids: string[] }> = { id: string; title: string; panels: { panel: P; index: number }[]; conceptIds: string[] };

/**
 * Group a chapter's panels into 4-koma strips. Uses `chapter.strips` when the backend sends them; otherwise
 * (and for panels no strip claims) cuts the flat panel list into groups of four. A short last strip keeps its real size.
 */
export function stripsOf<P extends { id: string; concept_ids: string[] }>(chapter: { panels: P[]; strips?: Strip[] }): StripView<P>[] {
  const index = new Map(chapter.panels.map((p, i) => [p.id, i] as const));
  const out: StripView<P>[] = [];
  const claimed = new Set<string>();
  for (const s of chapter.strips ?? []) {
    const panels = s.panel_ids.filter((id) => index.has(id) && !claimed.has(id)).map((id) => ({ panel: chapter.panels[index.get(id)!], index: index.get(id)! }));
    panels.forEach((x) => claimed.add(x.panel.id));
    if (panels.length) out.push({ id: s.id, title: s.title ?? "", panels, conceptIds: s.concept_ids ?? [...new Set(panels.flatMap((x) => x.panel.concept_ids))] });
  }
  const rest = chapter.panels.map((panel, i) => ({ panel, index: i })).filter((x) => !claimed.has(x.panel.id));
  for (let i = 0; i < rest.length; i += STRIP_SIZE) {
    const panels = rest.slice(i, i + STRIP_SIZE);
    out.push({ id: `strip-${out.length + 1}`, title: "", panels, conceptIds: [...new Set(panels.flatMap((x) => x.panel.concept_ids))] });
  }
  return out.sort((a, b) => a.panels[0].index - b.panels[0].index);
}
