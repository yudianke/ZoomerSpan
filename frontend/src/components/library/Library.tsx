"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import Cover from "@/components/Cover";
import ProgressBar from "@/components/work/ProgressBar";
import { listDocuments } from "@/lib/docs-api";
import { log, logError } from "@/lib/log";
import { useAllProgress } from "@/lib/progress";
import type { DocSummary } from "@/lib/types";
import UploadCard from "./UploadCard";

export default function Library() {
  const [docs, setDocs] = useState<DocSummary[] | null>(null);
  const [error, setError] = useState("");
  const progress = useAllProgress();

  const load = useCallback(async () => {
    setError("");
    try {
      const list = await listDocuments();
      log("library loaded", list.length, "documents");
      setDocs(list);
    } catch (e) {
      logError("library load failed", e);
      setError(e instanceof Error ? e.message : "Could not load your documents.");
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch on mount
    void load();
  }, [load]);

  return (
    <div className="wrap my-8">
      <h1 className="text-4xl font-bold">My bookshelf</h1>
      <p className="mt-1 text-muted">Each document is a series. Open one to pick a lesson and read it as a comic.</p>
      {error && (
        <p role="alert" className="mt-4 rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
          {error} <button type="button" onClick={load} className="ml-2 underline">Retry</button>
        </p>
      )}
      <ul aria-label="Documents" aria-busy={!docs && !error} className="mt-6 grid grid-cols-2 gap-5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {!docs && !error && [0, 1, 2].map((i) => <li key={i} className="aspect-3/4 animate-pulse rounded-xl bg-soft" />)}
        {docs?.map((d) => {
          const p = progress[d.id];
          const done = Object.values(p?.sections ?? {}).filter((s) => (s.readPct ?? 0) >= 1 && s.quiz?.correct).length;
          return (
            <li key={d.id}>
              <Link href={`/doc/${d.id}`} className="group block">
                <Cover title={d.title} className="transition group-hover:-translate-y-1 group-hover:shadow-xl" />
                <p className="mt-2 truncate font-bold group-hover:text-brand" title={d.title}>{d.title}</p>
                <p className="text-sm text-muted">{d.page_count} pages · {d.section_count} lessons</p>
                <ProgressBar value={done} max={d.section_count} label={`${d.title}: ${done} of ${d.section_count} lessons completed`} className="mt-1.5" />
                <p className="mt-1 text-xs text-muted">{p?.lastMode === "comic" && p.lastSectionId ? "Continue" : p?.lastPage ? `Last read: page ${p.lastPage}` : "New"}</p>
              </Link>
            </li>
          );
        })}
        <li className="col-span-2 sm:col-span-1 sm:col-start-auto">
          <UploadCard />
        </li>
      </ul>
    </div>
  );
}
