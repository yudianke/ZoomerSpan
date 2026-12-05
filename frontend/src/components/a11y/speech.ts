import type { Panel } from "@/lib/types";

/** Panel fields the text version uses; the newer story fields are optional so older chapters still work. */
export type TextPanel = Panel & {
  emphasis?: string[];
  role?: "pretraining" | "teach" | "summary" | null;
  sources?: { page: number; quote?: string }[];
};
export type TextChapter = {
  title: string;
  panels: TextPanel[];
  concepts?: { id: string; name: string; source_page: number }[];
  segments?: { id: string; title?: string; panel_ids: string[] }[];
  /** 4-koma strips; the text version groups panels by strip. */
  strips?: { id: string; title?: string; concept_ids?: string[]; panel_ids: string[] }[];
};

export const ROLE_LABEL = { pretraining: "Key terms first", teach: "Lesson", summary: "Recap" } as const;

/** Source pages of a panel, deduped and ordered. */
export function panelPages(panel: TextPanel, concepts: TextChapter["concepts"] = []): number[] {
  const own = [panel.source?.page, ...(panel.sources ?? []).map((s) => s.page)].filter((p) => typeof p === "number");
  // Older chapters carry no per-panel source: fall back to the pages of the concepts the panel teaches.
  const viaConcepts = own.length ? [] : panel.concept_ids.map((id) => concepts.find((c) => c.id === id)?.source_page);
  const pages = [...own, ...viaConcepts].filter((p): p is number => typeof p === "number" && p > 0);
  return [...new Set(pages)];
}

/** What the voice says for one panel. */
export function panelToSpeech(panel: TextPanel, index: number, total: number, concepts: TextChapter["concepts"] = []): string {
  const lines = panel.dialogue.map((d) => `${d.speaker} says: ${d.text}`);
  const pages = panelPages(panel, concepts);
  const src = pages.length ? [`Source: page ${pages.join(", ")}.`] : [];
  return [`Panel ${index + 1} of ${total}.`, `Scene: ${panel.scene}`, ...lines, ...src].join(" ");
}
