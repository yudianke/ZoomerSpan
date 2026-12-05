"use client";

import { useCallback } from "react";
import { en, zh, type Key } from "./dict";

/** Tiny i18n hook. The product language is fixed to English: the zh dictionary is kept for later but nothing selects it,
 *  and any language stored by an earlier version in localStorage is ignored. */
export type UiLang = "en" | "zh";
const ACTIVE: UiLang = "en";
const dicts: Record<UiLang, Record<Key, string>> = { en, zh };

export function useT() {
  return useCallback((key: Key, vars?: Record<string, string | number>) => {
    let text = dicts[ACTIVE][key] ?? en[key];
    if (vars) for (const [k, v] of Object.entries(vars)) text = text.replaceAll(`{${k}}`, String(v));
    return text;
  }, []);
}

/** Always English; the setter is a no-op (kept so existing callers compile). */
export function useUiLang(): [UiLang, (l: UiLang) => void] {
  return [ACTIVE, () => {}];
}
