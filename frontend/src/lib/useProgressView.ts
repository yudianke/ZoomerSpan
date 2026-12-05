"use client";

import { useEffect, useMemo, useState } from "react";
import { deriveProgress, type ProgressView } from "./learning";
import { fetchServerProgress, type ServerProgress } from "./progress-api";
import { readStreak, useDocProgress } from "./progress";
import type { DocumentDetail } from "./types";

/** Server progress when the real backend answers, else the local model. Refetches when local state changes. */
export function useProgressView(doc: DocumentDetail, docId: string): ProgressView & { server: boolean; modeChosen: boolean; currentSectionId?: string; hints: Record<string, string> } {
  const p = useDocProgress(docId);
  const [server, setServer] = useState<ServerProgress | null>(null);
  const stamp = p?.updatedAt;

  useEffect(() => {
    let live = true;
    fetchServerProgress(docId).then((s) => live && setServer(s));
    return () => { live = false; };
  }, [docId, stamp]);

  return useMemo(() => {
    const local = deriveProgress(doc, p, readStreak());
    if (!server) return { ...local, server: false, modeChosen: !!p?.mode, hints: {} };
    const sections: ProgressView["sections"] = {};
    const hints: Record<string, string> = {};
    for (const [sid, s] of Object.entries(server.sections)) {
      sections[sid] = { status: s.status, read_pct: (s.read_pct ?? 0) / 100, quiz_passed: !!s.quiz_passed };
      if (s.unlock_hint) hints[sid] = s.unlock_hint;
    }
    return {
      mode: server.mode, xp: server.xp, streak_days: server.streak_days ?? 0, modules: server.modules, sections,
      server: true, modeChosen: server.mode_chosen ?? true, currentSectionId: server.current_section_id ?? undefined, hints,
    };
  }, [doc, p, server]);
}
