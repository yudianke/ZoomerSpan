"use client";

import { useEffect, useState } from "react";
import { conceptsBySection, type ConceptSummary } from "@/lib/api/knowledge";
import ConceptLink from "./ConceptLink";

/** "Concepts in this section" strip. Renders nothing while loading or when the section has none. */
export default function ConceptChips({ documentId, sectionId }: { documentId: string; sectionId: string }) {
  const [concepts, setConcepts] = useState<ConceptSummary[]>([]);
  useEffect(() => {
    let live = true;
    conceptsBySection(documentId)
      .then((m) => live && setConcepts(m.get(sectionId) ?? []))
      .catch((e) => console.warn("[zs] ConceptChips failed", documentId, sectionId, e));
    return () => {
      live = false;
    };
  }, [documentId, sectionId]);
  if (!concepts.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Concepts in this section">
      <span className="text-sm font-semibold text-muted">Concepts:</span>
      {concepts.map((c) => (
        <ConceptLink key={c.id} id={c.id} name={c.name} />
      ))}
    </div>
  );
}
