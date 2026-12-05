"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { PageReader, type PageHighlight } from "@/components/page-reader";

// Standalone playground. ?doc=<id> (default "mock", served from /public/mock/pages), ?page=<n>, ?hl=<text>.
export default function Demo() {
  const params = useSearchParams();
  const doc = params.get("doc") ?? "mock";
  const [page, setPage] = useState(() => Math.max(1, parseInt(params.get("page") ?? "", 10) || 1));
  const hlText = params.get("hl");
  const hl: PageHighlight | undefined = hlText ? { text: hlText } : undefined;

  const change = (n: number) => {
    setPage(n);
    const u = new URL(window.location.href);
    u.searchParams.set("page", String(n));
    window.history.replaceState(null, "", u);
  };

  return (
    <main className="wrap flex h-dvh flex-col gap-3 py-4">
      <h1 className="text-xl font-extrabold text-navy">Page reader playground</h1>
      <div className="min-h-0 flex-1">
        <PageReader documentId={doc} page={page} onPageChange={change} highlight={hl} />
      </div>
    </main>
  );
}
