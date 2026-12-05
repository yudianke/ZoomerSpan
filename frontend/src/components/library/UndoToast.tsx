"use client";

import { useEffect } from "react";
import { useT } from "@/i18n/useI18n";

export const UNDO_MS = 8000;

/** "Removed · Undo" bar. Disappears by itself after 8 s; the document stays in Archived. */
export default function UndoToast({ onUndo, onDone }: { onUndo: () => void; onDone: () => void }) {
  const t = useT();
  useEffect(() => {
    const timer = setTimeout(onDone, UNDO_MS);
    return () => clearTimeout(timer);
  }, [onDone]);
  return (
    <div role="status" aria-live="polite" className="fixed bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-2xl bg-ink px-4 py-3 text-sm font-bold text-white shadow-xl">
      <span>{t("library.removed")} ·</span>
      <button type="button" onClick={onUndo} className="rounded-md px-1 text-yellow-300 underline focus-visible:outline-2 focus-visible:outline-white">{t("library.undo")}</button>
    </div>
  );
}
