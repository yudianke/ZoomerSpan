"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useDocProgress } from "@/lib/progress";
import { sectionForPage } from "@/lib/sections";
import { useDoc } from "./DocContext";
import Sidebar from "./Toc";

/** Original-reading chrome: virtualized contents / page list on the left, the page reader (children) on the right. */
export default function ReaderShell({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const { doc } = useDoc();
  const search = useSearchParams();
  const progress = useDocProgress(id);
  const [drawer, setDrawer] = useState(false);
  const page = Math.min(doc.page_count, Math.max(1, Number(search.get("page")) || progress?.lastPage || 1));
  const section = sectionForPage(doc.sections, page);

  return (
    <div className="flex min-h-[calc(100dvh-4.5rem)]">
      <aside
        aria-label="Document navigation"
        className={`${drawer ? "fixed inset-y-0 left-0 z-40 w-80 max-w-[85vw] shadow-2xl" : "hidden"} bg-white lg:sticky lg:top-18 lg:z-0 lg:block lg:h-[calc(100dvh-4.5rem)] lg:w-80 lg:shrink-0 lg:border-r lg:border-line lg:shadow-none`}
      >
        <div className="flex items-center justify-between border-b border-line p-3 lg:hidden">
          <strong className="truncate">{doc.title}</strong>
          <button type="button" onClick={() => setDrawer(false)} className="btn btn-outline px-3 py-1">Close</button>
        </div>
        <div className="h-[calc(100%-3.5rem)] lg:h-full">
          <Sidebar doc={doc} mode="original" currentPage={page} onNavigate={() => setDrawer(false)} />
        </div>
      </aside>
      {drawer && <button type="button" aria-label="Close navigation" onClick={() => setDrawer(false)} className="fixed inset-0 z-30 bg-black/30 lg:hidden" />}
      <div className="min-w-0 flex-1">
        <h1 className="sr-only">Original text: {doc.title}</h1>
        <div className="sticky top-18 z-20 flex flex-wrap items-center gap-3 border-b border-line bg-white px-4 py-2">
          <button type="button" onClick={() => setDrawer(true)} className="btn btn-outline px-3 py-1 lg:hidden">Contents</button>
          <Link href={`/doc/${id}`} className="text-sm font-bold text-brand hover:underline">← {doc.title}</Link>
          <p className="min-w-0 flex-1 truncate text-sm text-muted">Original text{section ? ` · ${section.title}` : ""}</p>
        </div>
        {children}
      </div>
    </div>
  );
}
