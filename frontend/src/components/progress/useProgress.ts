"use client";

import { useCallback, useEffect, useState } from "react";
import {
  getProgress, reportSection, setMode as apiSetMode,
  type DocumentProgress, type ProgressMode, type ReportResult, type SectionReport,
} from "@/lib/api/progress";

type Store = { documentId: string; progress: DocumentProgress | null; error: string | null; result: ReportResult | null };

/** Progress for one document: state, mode switch, and section reporting with the reward result. */
export function useProgress(documentId: string | null | undefined) {
  const [store, setStore] = useState<Store | null>(null);
  const mine = store && store.documentId === documentId ? store : null; // ignore state left over from another document

  const patch = useCallback((id: string, next: Partial<Store>) =>
    setStore((s) => ({ documentId: id, progress: null, error: null, result: null, ...(s && s.documentId === id ? s : {}), ...next })), []);

  const refresh = useCallback(async () => {
    if (!documentId) return null;
    try {
      const progress = await getProgress(documentId);
      patch(documentId, { progress, error: null });
      return progress;
    } catch (e) {
      patch(documentId, { error: e instanceof Error ? e.message : "Could not load progress." });
      return null;
    }
  }, [documentId, patch]);

  useEffect(() => {
    if (!documentId) return;
    let live = true;
    getProgress(documentId)
      .then((progress) => live && patch(documentId, { progress, error: null }))
      .catch((e) => live && patch(documentId, { error: e instanceof Error ? e.message : "Could not load progress." }));
    return () => { live = false; };
  }, [documentId, patch]);

  const setMode = useCallback(async (mode: ProgressMode) => {
    if (!documentId) return;
    setStore((s) => (s && s.documentId === documentId && s.progress ? { ...s, progress: { ...s.progress, mode, mode_chosen: true } } : s)); // instant
    try { patch(documentId, { progress: await apiSetMode(documentId, mode) }); } catch (e) {
      patch(documentId, { error: e instanceof Error ? e.message : "Could not change mode." });
      void refresh();
    }
  }, [documentId, patch, refresh]);

  /** Report reading/quiz progress. Resolves with the reward payload (xp, unlocks, badges, module result). */
  const report = useCallback(async (sectionId: string, body: SectionReport) => {
    if (!documentId) return null;
    try {
      const result = await reportSection(documentId, sectionId, body);
      patch(documentId, { result });
      void refresh();
      return result;
    } catch (e) {
      patch(documentId, { error: e instanceof Error ? e.message : "Could not save progress." });
      return null;
    }
  }, [documentId, patch, refresh]);

  return {
    progress: mine?.progress ?? null,
    loading: Boolean(documentId) && !mine?.progress && !mine?.error,
    error: mine?.error ?? null,
    refresh, setMode, report,
    lastResult: mine?.result ?? null,
    clearResult: () => documentId && patch(documentId, { result: null }),
  };
}
