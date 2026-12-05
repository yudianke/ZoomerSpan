import type { Metadata } from "next";
import { Suspense } from "react";
import ConceptWiki from "@/components/knowledge/ConceptWiki";
import KnowledgeShell from "@/components/knowledge/KnowledgeShell";

export const metadata: Metadata = { title: "Concept wiki · ZoomerSpan" };

async function Wiki({ params }: { params: Promise<{ conceptId: string }> }) {
  const { conceptId } = await params;
  return <ConceptWiki key={conceptId} conceptId={decodeURIComponent(conceptId)} />;
}

export default function WikiPage({ params }: { params: Promise<{ conceptId: string }> }) {
  return (
    <KnowledgeShell>
      <Suspense>
        <Wiki params={params} />
      </Suspense>
    </KnowledgeShell>
  );
}
