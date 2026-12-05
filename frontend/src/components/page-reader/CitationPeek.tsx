"use client";

import { useEffect, useMemo, useState } from "react";
import { locateQuote, type Located } from "@/lib/api/locate";
import PageReader from "./PageReader";
import type { Citation, PageHighlight } from "./types";

type Props = {
  documentId: string;
  citation: Citation;
  /** "Open in full reader": navigate to the document page, e.g. /doc/{id}?page=N. */
  onOpenFull?: (citation: Citation) => void;
  onClose?: () => void;
};

/**
 * Source peek for a comic panel: slides in from the right on desktop (bottom sheet on mobile) over the
 * comic reader, shows the cited page with the passage highlighted, and never navigates away.
 */
export default function CitationPeek({ documentId, citation, onOpenFull, onClose }: Props) {
  const [page, setPage] = useState(citation.page);
  const [lastCitation, setLastCitation] = useState(citation);
  if (lastCitation !== citation) {
    // A new citation (another panel) re-targets the drawer.
    setLastCitation(citation);
    setPage(citation.page);
  }

  // The backend's /locate answer wins; if it finds nothing (or is unreachable) PageView fuzzy-matches the quote on the text layer.
  const quote = citation.quote?.trim() ?? "";
  const hasBoxes = !!(citation.bbox || citation.bboxes?.length);
  const askKey = `${documentId}:${citation.page}:${citation.sectionId ?? ""}:${quote}`;
  const [located, setLocated] = useState<{ key: string; hit: Located | null } | null>(null);
  useEffect(() => {
    if (!quote || hasBoxes) return;
    let alive = true;
    locateQuote(documentId, quote, { page: citation.page, sectionId: citation.sectionId }).then((hit) => {
      if (!alive) return;
      console.info(`[zs] citation-peek locate ${hit ? `${hit.method} p${hit.page} x${hit.bboxes.length}` : "none, fuzzy fallback"}`);
      setLocated({ key: askKey, hit });
      if (hit) setPage(hit.page);
    });
    return () => { alive = false; };
  }, [askKey, documentId, quote, hasBoxes, citation.page, citation.sectionId]);

  const highlight = useMemo<PageHighlight>(() => {
    if (hasBoxes) return { page: citation.page, bbox: citation.bbox, bboxes: citation.bboxes };
    if (!quote) return { page: citation.page };
    if (located?.key !== askKey) return { page: citation.page }; // /locate still pending: no guess yet
    return located.hit ? { page: located.hit.page, bboxes: located.hit.bboxes } : { page: citation.page, quote };
  }, [citation.page, citation.bbox, citation.bboxes, quote, hasBoxes, located, askKey]);

  useEffect(() => {
    console.info(`[zs] citation-peek open doc=${documentId} page=${citation.page}`);
  }, [documentId, citation.page]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside
      role="complementary"
      aria-label="Source page"
      data-testid="citation-peek"
      className="fixed inset-x-0 bottom-0 z-40 flex h-[62dvh] flex-col rounded-t-2xl border border-line bg-white shadow-2xl md:inset-y-0 md:left-auto md:right-0 md:h-auto md:w-[min(32rem,48vw)] md:rounded-none md:rounded-l-2xl"
    >
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <strong className="text-navy">{citation.label ?? "Source"}</strong>
        <span className="text-sm text-muted">page {citation.page}</span>
        <div className="ml-auto flex gap-2">
          {onOpenFull && (
            <button
              type="button"
              className="btn btn-outline !px-3 !py-1.5 text-sm"
              onClick={() => {
                console.info("[zs] citation-peek open full reader", citation.page);
                onOpenFull({ ...citation, page });
              }}
            >
              Open in full reader
            </button>
          )}
          {onClose && (
            <button type="button" className="btn btn-outline !px-3 !py-1.5 text-sm" onClick={onClose} aria-label="Close source">
              ✕
            </button>
          )}
        </div>
      </div>
      <div className="min-h-0 flex-1 p-2">
        <PageReader documentId={documentId} page={page} onPageChange={setPage} highlight={highlight} compact className="!h-full !rounded-xl" />
      </div>
    </aside>
  );
}
