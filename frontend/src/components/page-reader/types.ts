import type { BBox, PageFigure } from "@/lib/api/pages";

/** Highlight a passage when arriving from a citation. Prefer bbox/bboxes (fractions of the page, from the
 *  backend); `quote` (alias `text`) is fuzzy-matched against the text layer when no bbox is given. */
export type PageHighlight = { page?: number; bbox?: BBox; bboxes?: BBox[]; quote?: string; text?: string };

/** A comic panel's pointer back to the source page. */
export type Citation = { page: number; quote?: string; bbox?: BBox; bboxes?: BBox[]; label?: string; sectionId?: string };

export type PageReaderProps = {
  documentId: string;
  /** Current page, 1-based. Controlled: update it from onPageChange. */
  page: number;
  onPageChange: (page: number) => void;
  highlight?: PageHighlight;
  /** Fired when the user opens a figure (click on its hotspot or on a "Figure x.y" reference). */
  onFigureSelect?: (figure: PageFigure, page: number) => void;
  /** Compact mode for drawers: no thumbnails, search or fit buttons; fits page width. */
  compact?: boolean;
  className?: string;
};
