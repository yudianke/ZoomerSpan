// Reading progress in localStorage (migrate to a backend endpoint once one exists).
import { useSyncExternalStore } from "react";

const KEY = "zs.progress.v1";
export type SectionProgress = {
  panel: number;
  view: "scroll" | "paged";
  /** 0..1, share of the comic read (1 once the end page was reached). */
  readPct?: number;
  quiz?: { correct: boolean };
  /** Free mode only: the learner skipped the quiz. */
  skipped?: boolean;
  spentMs?: number;
};
export type LearnMode = "free" | "mandatory";
/** Per-series reader settings. */
export type ReaderSettings = { view: "scroll" | "paged"; taps: boolean; invert: boolean; guideSeen: boolean };
export const DEFAULT_READER: ReaderSettings = { view: "scroll", taps: true, invert: false, guideSeen: false };
export type DocProgress = {
  lastPage?: number;
  lastSectionId?: string;
  lastMode?: "original" | "comic";
  zoom?: number;
  mode?: LearnMode;
  reader?: Partial<ReaderSettings>;
  xp?: number;
  badges?: string[];
  sections: Record<string, SectionProgress>;
  updatedAt?: number;
};
type All = Record<string, DocProgress>;

const EMPTY: All = {};
let raw: string | null = null;
let cache: All = EMPTY;
const listeners = new Set<() => void>();

function read(): All {
  if (typeof localStorage === "undefined") return EMPTY;
  const now = localStorage.getItem(KEY);
  if (now !== raw) {
    raw = now;
    try { cache = now ? JSON.parse(now) : EMPTY; } catch { cache = EMPTY; }
  }
  return cache;
}

export function updateProgress(docId: string, patch: (p: DocProgress) => DocProgress | void) {
  const all = read();
  const prev: DocProgress = all[docId] ?? { sections: {} };
  const draft = structuredClone(prev);
  const next = (patch(draft) ?? draft) as DocProgress;
  next.updatedAt = Date.now();
  const merged = { ...all, [docId]: next };
  raw = JSON.stringify(merged);
  cache = merged;
  localStorage.setItem(KEY, raw);
  listeners.forEach((l) => l());
}

// Streak is account-wide, not per document.
const STREAK_KEY = "zs.streak.v1";
export function touchStreak(): { days: number; last: string } {
  const today = new Date().toISOString().slice(0, 10);
  let s = { days: 0, last: "" };
  try { s = JSON.parse(localStorage.getItem(STREAK_KEY) ?? "") ?? s; } catch { /* first visit */ }
  if (s.last !== today) {
    const yesterday = new Date(Date.now() - 864e5).toISOString().slice(0, 10);
    s = { days: s.last === yesterday ? s.days + 1 : 1, last: today };
    localStorage.setItem(STREAK_KEY, JSON.stringify(s));
  }
  return s;
}
export const readStreak = (): number => {
  try { return JSON.parse(localStorage.getItem(STREAK_KEY) ?? "").days ?? 0; } catch { return 0; }
};

export const patchSection = (docId: string, sid: string, patch: Partial<SectionProgress>) =>
  updateProgress(docId, (p) => {
    p.sections[sid] = { ...(p.sections[sid] ?? { panel: 0, view: "scroll" }), ...patch };
  });

const subscribe = (l: () => void) => {
  listeners.add(l);
  window.addEventListener("storage", l);
  return () => {
    listeners.delete(l);
    window.removeEventListener("storage", l);
  };
};

export const useAllProgress = () => useSyncExternalStore(subscribe, read, () => EMPTY);
export const useDocProgress = (docId: string): DocProgress | undefined => useAllProgress()[docId];
export const readDocProgress = (docId: string): DocProgress | undefined => read()[docId];
