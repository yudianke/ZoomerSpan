"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect } from "react";
import StatusDot from "@/components/doc/StatusDot";
import { useDoc } from "@/components/doc/DocContext";
import PageReader from "@/components/page-reader";
import { log } from "@/lib/log";
import { updateProgress, useDocProgress } from "@/lib/progress";
import { sectionForPage } from "@/lib/sections";
import OriginalReader from "./OriginalReader";

/** Mount point of the original-text reader: zs-page-reader's <PageReader>; `?reader=basic` uses the built-in fallback. */
export default function ReadPage() {
  const { id } = useParams<{ id: string }>();
  const { doc } = useDoc();
  const router = useRouter();
  const search = useSearchParams();
  const progress = useDocProgress(id);
  const page = Math.min(doc.page_count, Math.max(1, Number(search.get("page")) || progress?.lastPage || 1));
  const highlight = search.get("highlight") ?? undefined;
  const section = sectionForPage(doc.sections, page);

  useEffect(() => {
    log("original page", id, page);
    updateProgress(id, (p) => { p.lastPage = page; p.lastMode = "original"; });
  }, [id, page]);

  const onPageChange = useCallback((n: number) => {
    router.replace(`/doc/${id}/read?page=${n}`, { scroll: false });
  }, [id, router]);

  if (search.get("reader") === "basic") return <OriginalReader />;
  return (
    <div className="mx-auto max-w-6xl px-4 py-4">
      {section && (
        <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl bg-sky px-4 py-2.5">
          <p className="min-w-0 flex-1 truncate"><span className="text-sm text-muted">Section</span> <strong>{section.title}</strong> <span className="text-sm text-muted">· pp. {section.page_start}–{section.page_end}</span></p>
          <StatusDot status={section.status} withLabel />
          <Link href={`/doc/${id}/section/${section.id}`} className="btn btn-primary px-4 py-1.5">{section.status === "ready" ? "Read as comic" : "Make this a comic"}</Link>
        </div>
      )}
      <PageReader documentId={id} page={page} onPageChange={onPageChange} highlight={highlight ? { text: highlight } : undefined} />
    </div>
  );
}
