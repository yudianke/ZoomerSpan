import type { Metadata } from "next";
import { Suspense } from "react";
import ConceptGraph from "@/components/knowledge/ConceptGraph";
import KnowledgeShell from "@/components/knowledge/KnowledgeShell";

export const metadata: Metadata = { title: "Concept map · ZoomerSpan" };

async function Graph({ params }: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await params;
  return <ConceptGraph key={documentId} documentId={decodeURIComponent(documentId)} />;
}

export default function GraphPage({ params }: { params: Promise<{ documentId: string }> }) {
  return (
    <KnowledgeShell wide>
      <Suspense>
        <Graph params={params} />
      </Suspense>
    </KnowledgeShell>
  );
}
