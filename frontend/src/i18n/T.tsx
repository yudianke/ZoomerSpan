"use client";

import type { Key } from "./dict";
import { useT } from "./useI18n";

/** Translated text for server components. */
export default function T({ k, vars }: { k: Key; vars?: Record<string, string | number> }) {
  return <>{useT()(k, vars)}</>;
}
