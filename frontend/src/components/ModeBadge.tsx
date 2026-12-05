"use client";

import { useEffect, useSyncExternalStore } from "react";
import { useT } from "@/i18n/useI18n";
import { getMode, modeSnapshot, subscribeMode } from "@/lib/mode";

/** Shows when the document API is the in-browser mock instead of the real backend. */
export default function ModeBadge() {
  const t = useT();
  const mode = useSyncExternalStore(subscribeMode, modeSnapshot, () => null);
  useEffect(() => void getMode(), []);
  if (mode !== "mock") return null;
  return (
    <span title={t("mode.demoTitle")} className="rounded-full bg-amber-100 px-3 py-1 text-sm font-bold text-amber-900">
      {t("mode.demoData")}
    </span>
  );
}
