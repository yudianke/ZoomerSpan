"use client";

import { useCallback, useEffect, useSyncExternalStore } from "react";
import { en, zh, type Key } from "./dict";

/** Tiny i18n: a localStorage-backed store + `useT()`. No dependency; the UI is two languages and a flat dictionary. */
export type UiLang = "en" | "zh";
/** Language of generated comics and quizzes; "auto" follows the textbook. */
export type ContentLang = "auto" | "zh-CN" | "en";
export type GenPrefsLang = { output_language: ContentLang; keep_terms_in_source_language: boolean };

const KEYS = { ui: "zs.lang.ui", content: "zs.lang.content", terms: "zs.lang.keepTerms" };
const EVENT = "zs-lang-change";
const dicts: Record<UiLang, Record<Key, string>> = { en, zh };

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* storage unavailable: the choice lasts for this page only */ }
  window.dispatchEvent(new Event(EVENT));
}
function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => { window.removeEventListener(EVENT, cb); window.removeEventListener("storage", cb); };
}

function initialUi(): UiLang {
  const saved = read(KEYS.ui);
  if (saved === "en" || saved === "zh") return saved;
  return typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en";
}

export function useUiLang(): [UiLang, (l: UiLang) => void] {
  const lang = useSyncExternalStore(subscribe, initialUi, () => "en" as UiLang);
  const set = useCallback((l: UiLang) => write(KEYS.ui, l), []);
  useEffect(() => { document.documentElement.lang = lang === "zh" ? "zh-CN" : "en"; }, [lang]);
  return [lang, set];
}

export function useT() {
  const [lang] = useUiLang();
  return useCallback((key: Key, vars?: Record<string, string | number>) => {
    let text = dicts[lang][key] ?? en[key];
    if (vars) for (const [k, v] of Object.entries(vars)) text = text.replaceAll(`{${k}}`, String(v));
    return text;
  }, [lang]);
}

/** Generation language preference (separate from the UI language), persisted across sessions. */
export function useContentLang(): [GenPrefsLang, (p: Partial<GenPrefsLang>) => void] {
  const output = useSyncExternalStore(subscribe, () => read(KEYS.content) ?? "auto", () => "auto");
  const terms = useSyncExternalStore(subscribe, () => read(KEYS.terms) !== "0", () => true);
  const set = useCallback((p: Partial<GenPrefsLang>) => {
    if (p.output_language) write(KEYS.content, p.output_language);
    if (p.keep_terms_in_source_language !== undefined) write(KEYS.terms, p.keep_terms_in_source_language ? "1" : "0");
  }, []);
  return [{ output_language: output as ContentLang, keep_terms_in_source_language: terms }, set];
}
