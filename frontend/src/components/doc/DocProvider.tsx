"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { getDocument } from "@/lib/docs-api";
import { log, logError } from "@/lib/log";
import type { DocumentDetail, SectionStatus } from "@/lib/types";
import { DocCtx } from "./DocContext";

const POLL_MS = 2500;

export default function DocProvider({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    try {
      const next = await getDocument(id);
      setDoc((prev) => (prev && JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
      setError("");
    } catch (e) {
      logError("document load failed", id, e);
      setError(e instanceof Error ? e.message : "Could not load this document.");
    }
  }, [id]);

  useEffect(() => {
    log("open document", id);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch on mount / id change
    void reload();
  }, [reload, id]);

  const generating = doc?.sections.some((s) => s.status === "generating") ?? false;
  useEffect(() => {
    if (!generating) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [generating, reload]);

  const setStatus = useCallback((sectionId: string, status: SectionStatus) => {
    setDoc((prev) => prev && { ...prev, sections: prev.sections.map((s) => (s.id === sectionId ? { ...s, status } : s)) });
  }, []);
  const ctx = useMemo(() => (doc ? { doc, reload, setStatus } : null), [doc, reload, setStatus]);

  if (error && !doc) {
    return (
      <div className="wrap my-10">
        <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
          {error} <button type="button" onClick={reload} className="ml-2 underline">Retry</button>
          <Link href="/library" className="ml-4 underline">Back to library</Link>
        </p>
      </div>
    );
  }
  if (!ctx || !doc) {
    return <div aria-busy="true" className="wrap my-10"><div className="card h-64 animate-pulse bg-soft" /><p className="sr-only">Loading document…</p></div>;
  }

  return <DocCtx.Provider value={ctx}>{children}</DocCtx.Provider>;
}
