import type { Metadata } from "next";
import { Suspense } from "react";
import KnowledgeShell from "@/components/knowledge/KnowledgeShell";
import SearchView from "@/components/knowledge/SearchView";

export const metadata: Metadata = { title: "Search · ZoomerSpan" };

export default function SearchPage() {
  return (
    <KnowledgeShell>
      <Suspense>
        <SearchView />
      </Suspense>
    </KnowledgeShell>
  );
}
