import type { BBox, PageFigure } from "@/lib/api/pages";

/** Highlight a passage when arriving from a citation: by bbox (fractions of the page) and/or by text. */
export type PageHighlight = { page?: number; bbox?: BBox; text?: string };

export type PageReaderProps = {
  documentId: string;
  /** Current page, 1-based. Controlled: update it from onPageChange. */
  page: number;
  onPageChange: (page: number) => void;
  highlight?: PageHighlight;
  /** Fired when the user opens a figure (click on its hotspot or on a "Figure x.y" reference). */
  onFigureSelect?: (figure: PageFigure, page: number) => void;
  className?: string;
};
