"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { CitationPeek, PageReader, type PageHighlight } from "@/components/page-reader";

// Standalone playground. ?doc=<id> (default "mock", served from /public/mock/pages), ?page=<n>, ?hl=<text>.
export default function Demo() {
  const params = useSearchParams();
  const doc = params.get("doc") ?? "mock";
  const [page, setPage] = useState(() => Math.max(1, parseInt(params.get("page") ?? "", 10) || 1));
  const hlText = params.get("hl");
  const hl: PageHighlight | undefined = hlText ? { quote: hlText } : undefined;
  const [peek, setPeek] = useState(params.get("peek") === "1");

  const change = (n: number) => {
    setPage(n);
    const u = new URL(window.location.href);
    u.searchParams.set("page", String(n));
    window.history.replaceState(null, "", u);
  };

  return (
    <main className="wrap flex h-dvh flex-col gap-3 py-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-extrabold text-navy">Page reader playground</h1>
        <button type="button" className="btn btn-outline !px-3 !py-1.5 text-sm" onClick={() => setPeek((v) => !v)}>
          Toggle CitationPeek (p.3 quote)
        </button>
      </div>
      <div className="min-h-0 flex-1">
        <PageReader documentId={doc} page={page} onPageChange={change} highlight={hl} className="!h-full" />
      </div>
      {peek && (
        <CitationPeek
          documentId={doc}
          citation={{ page: 3, quote: "Enzymes lower the activation energy, temperature and pH change an enzyme's shape" }}
          onOpenFull={(c) => setPage(c.page)}
          onClose={() => setPeek(false)}
        />
      )}
    </main>
  );
}
