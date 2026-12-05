"use client";

// Reading preferences: stored in localStorage, applied to <html> as CSS variables and data attributes
// so every page (library, series, reader, quiz, search) follows them. See a11y.css for the rules.
import { useSyncExternalStore } from "react";
import { log } from "@/lib/log";

export type FontChoice = "default" | "atkinson" | "dyslexic";
export type ContrastChoice = "system" | "normal" | "high";
export type MotionChoice = "system" | "reduce";
export type LineHeightChoice = "default" | "comfortable" | "extra";

export type A11ySettings = {
  /** Multiplier on the root font size (all rem sizes follow). */
  fontScale: number;
  lineHeight: LineHeightChoice;
  font: FontChoice;
  contrast: ContrastChoice;
  motion: MotionChoice;
  /** Show the text version of a comic instead of the art. */
  textMode: boolean;
  /** SpeechSynthesis rate, 0.5 to 2. */
  rate: number;
};

export const DEFAULT_A11Y: A11ySettings = {
  fontScale: 1,
  lineHeight: "default",
  font: "default",
  contrast: "system",
  motion: "system",
  textMode: false,
  rate: 1,
};

export const STORAGE_KEY = "zs.a11y.v1";
export const FONT_SCALE = { min: 0.9, max: 2, step: 0.1 };
export const LINE_HEIGHTS: Record<LineHeightChoice, number | null> = { default: null, comfortable: 1.75, extra: 2.1 };

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

function sanitize(raw: unknown): A11ySettings {
  const r = (raw && typeof raw === "object" ? raw : {}) as Partial<A11ySettings>;
  const pick = <T extends string>(v: unknown, ok: readonly T[], d: T): T => (ok.includes(v as T) ? (v as T) : d);
  return {
    fontScale: typeof r.fontScale === "number" ? clamp(Math.round(r.fontScale * 10) / 10, FONT_SCALE.min, FONT_SCALE.max) : 1,
    lineHeight: pick(r.lineHeight, ["default", "comfortable", "extra"], "default"),
    font: pick(r.font, ["default", "atkinson", "dyslexic"], "default"),
    contrast: pick(r.contrast, ["system", "normal", "high"], "system"),
    motion: pick(r.motion, ["system", "reduce"], "system"),
    textMode: r.textMode === true,
    rate: typeof r.rate === "number" ? clamp(r.rate, 0.5, 2) : 1,
  };
}

const prefers = (q: string) => typeof window !== "undefined" && window.matchMedia(q).matches;

/** Write the settings onto <html>. "system" choices resolve from the device preference here. */
export function applySettings(s: A11ySettings) {
  if (typeof document === "undefined") return;
  const el = document.documentElement;
  const lh = LINE_HEIGHTS[s.lineHeight];
  el.style.setProperty("--a11y-font-scale", String(s.fontScale));
  if (lh) el.style.setProperty("--a11y-line-height", String(lh));
  else el.style.removeProperty("--a11y-line-height");
  el.dataset.a11yFont = s.font;
  el.dataset.a11yLh = s.lineHeight;
  el.dataset.a11yContrast = s.contrast === "system" ? (prefers("(prefers-contrast: more)") ? "high" : "normal") : s.contrast;
  el.dataset.a11yMotion = s.motion === "system" ? (prefers("(prefers-reduced-motion: reduce)") ? "reduce" : "normal") : s.motion;
}

let current: A11ySettings = DEFAULT_A11Y;
let loaded = false;
const listeners = new Set<() => void>();

function load(): A11ySettings {
  if (loaded || typeof window === "undefined") return current;
  loaded = true;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw) current = sanitize(JSON.parse(raw));
  } catch (e) {
    log("a11y settings unreadable, using defaults", e);
  }
  window.addEventListener("storage", (e) => {
    if (e.key !== STORAGE_KEY) return;
    try { current = sanitize(e.newValue ? JSON.parse(e.newValue) : {}); } catch { current = DEFAULT_A11Y; }
    applySettings(current);
    listeners.forEach((l) => l());
  });
  return current;
}

export function getSettings(): A11ySettings {
  return load();
}

export function updateSettings(patch: Partial<A11ySettings>) {
  current = sanitize({ ...load(), ...patch });
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
  } catch (e) {
    log("a11y settings not saved", e);
  }
  applySettings(current);
  log("a11y settings", current);
  listeners.forEach((l) => l());
}

export function resetSettings() {
  updateSettings({ ...DEFAULT_A11Y });
}

function subscribe(fn: () => void) {
  load();
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

/** Current settings plus setters. Server render and hydration see the defaults. */
export function useA11ySettings() {
  const settings = useSyncExternalStore(subscribe, getSettings, () => DEFAULT_A11Y);
  return { settings, update: updateSettings, reset: resetSettings };
}

/** True when motion should be minimised: the user setting or the device preference. */
export function useReducedMotion(): boolean {
  const { settings } = useA11ySettings();
  const device = useSyncExternalStore(
    (fn) => {
      const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
      mq.addEventListener("change", fn);
      return () => mq.removeEventListener("change", fn);
    },
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    () => false,
  );
  return settings.motion === "reduce" || device;
}

// ---- polite live region announcements (rendered once by <A11yRoot />) ----
let message = "";
const msgListeners = new Set<() => void>();

/** Announce a short status to screen readers through the shared polite live region. */
export function announce(text: string) {
  // Toggle a trailing NBSP so repeating the same message is still announced.
  message = message === text ? `${text} ` : text;
  msgListeners.forEach((l) => l());
}
export function useAnnouncement(): string {
  return useSyncExternalStore((fn) => { msgListeners.add(fn); return () => { msgListeners.delete(fn); }; }, () => message, () => "");
}
