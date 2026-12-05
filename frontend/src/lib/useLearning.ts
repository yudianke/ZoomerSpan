"use client";

import { useCallback, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useProgress } from "@/components/progress";
import type { Badge, DocumentProgress, ModuleResultData, ProgressMode, ReportResult, SectionReport } from "@/lib/api/progress";
import { deriveProgress, type ProgressView } from "./learning";
import { log } from "./log";
import { modeSnapshot, subscribeMode } from "./mode";
import { patchSection, readDocProgress, readStreak, updateProgress, useDocProgress } from "./progress";
import type { DocumentDetail } from "./types";

export type LearningView = ProgressView & {
  /** True when the numbers come from the backend (GET /progress); false = offline fallback from localStorage. */
  server: boolean;
  modeChosen: boolean;
  currentSectionId?: string;
  hints: Record<string, string>;
  level: number;
  badges: Badge[];
};

function fromServer(sp: DocumentProgress): LearningView {
  const sections: ProgressView["sections"] = {};
  const hints: Record<string, string> = {};
  for (const [sid, s] of Object.entries(sp.sections)) {
    sections[sid] = { status: s.status, read_pct: (s.read_pct ?? 0) / 100, quiz_passed: !!s.quiz_passed };
    if (s.unlock_hint) hints[sid] = s.unlock_hint;
  }
  return {
    mode: sp.mode, xp: sp.xp, streak_days: sp.streak?.streak_days ?? sp.streak_days ?? 0, modules: sp.modules, sections,
    server: true, modeChosen: sp.mode_chosen ?? true, currentSectionId: sp.current_section_id ?? undefined, hints, level: sp.level, badges: sp.badges ?? [],
  };
}

const worthShowing = (r: ReportResult) => r.xp_gained > 0 || r.badges.length > 0 || r.unlocked.length > 0 || r.level_up;

/**
 * Learning state of one document. The backend (useProgress) is the source of truth for XP, streak, badges,
 * lock state and module results; localStorage only keeps what the reader needs while the backend is unreachable.
 */
export function useLearning(doc: DocumentDetail, docId: string) {
  const local = useDocProgress(docId);
  const backend = useSyncExternalStore(subscribeMode, modeSnapshot, () => null);
  const sp = useProgress(backend === "real" ? docId : null);
  const { report: spReport, setMode: spSetMode } = sp;
  const [reward, setReward] = useState<ReportResult | null>(null);
  const [moduleResult, setModuleResult] = useState<ModuleResultData | null>(null);
  // In free mode the backend completes a module when its last lesson is read, before the quiz. The result waits here
  // and is only shown once the lesson quiz has been answered.
  const pendingModule = useRef<Record<string, ModuleResultData>>({});

  const view = useMemo<LearningView>(() => {
    if (sp.progress) return fromServer(sp.progress);
    const l = deriveProgress(doc, local, readStreak());
    // While the first answer is on its way, do not flash the mode chooser.
    return { ...l, server: false, modeChosen: !!local?.mode || sp.loading, hints: {}, level: 1, badges: [] };
  }, [doc, local, sp.progress, sp.loading]);

  /** Report progress. Local state is patched first so the lesson survives an unreachable backend. */
  const report = useCallback(async (sid: string, body: SectionReport) => {
    if (body.read_pct !== undefined) patchSection(docId, sid, { readPct: Math.max(readDocProgress(docId)?.sections[sid]?.readPct ?? 0, body.read_pct / 100) });
    if (body.quiz_kind !== "practice" && body.quiz_passed !== undefined) patchSection(docId, sid, { quiz: { correct: body.quiz_passed || !!readDocProgress(docId)?.sections[sid]?.quiz?.correct }, skipped: false });
    if (backend !== "real") return null;
    const result = await spReport(sid, body);
    log("progress report", sid, JSON.stringify(body), result ? `xp+${result.xp_gained} unlocked=${result.unlocked.join(",")} module=${!!result.module_result}` : "FAILED (offline fallback)");
    if (result) {
      if (worthShowing(result)) setReward(result);
      if (result.module_result && body.quiz_kind !== "final") pendingModule.current[sid] = result.module_result;
      if (body.quiz_kind === "final") {
        // A result that arrives with this quiz report (challenge mode) is shown as is; one held back from the reading
        // report (free mode) is shown only when the quiz was passed, so a failed attempt never says "Module cleared".
        const ready = result.module_result ?? (body.quiz_passed ? pendingModule.current[sid] : undefined);
        if (body.quiz_passed || result.module_result) delete pendingModule.current[sid];
        if (ready) setModuleResult(ready);
      }
    }
    return result;
  }, [backend, docId, spReport]);

  const setMode = useCallback(async (mode: ProgressMode) => {
    updateProgress(docId, (p) => { p.mode = mode; });
    if (backend === "real") await spSetMode(mode);
  }, [backend, docId, spSetMode]);

  return {
    view, report, setMode, loading: sp.loading,
    /** The latest report that earned something to show (XP, badge, unlock, level-up): feed to `<RewardLayer>`. */
    lastResult: reward, clearResult: useCallback(() => setReward(null), []),
    moduleResult, clearModuleResult: useCallback(() => setModuleResult(null), []),
  };
}

export type Learning = ReturnType<typeof useLearning>;
