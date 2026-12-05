"use client";

import { useEffect, useSyncExternalStore } from "react";
import { getMode, modeSnapshot, subscribeMode } from "@/lib/mode";

/** Shows when the document API is the in-browser mock instead of the real backend. */
export default function ModeBadge() {
  const mode = useSyncExternalStore(subscribeMode, modeSnapshot, () => null);
  useEffect(() => void getMode(), []);
  if (mode !== "mock") return null;
  return (
    <span title="The backend has no /api/documents yet, so the library runs on in-browser sample data. Set NEXT_PUBLIC_MOCK_BACKEND=off to force the real API." className="rounded-full bg-amber-100 px-3 py-1 text-sm font-bold text-amber-900">
      Demo data
    </span>
  );
}
