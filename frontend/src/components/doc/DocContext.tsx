"use client";

import { createContext, useContext } from "react";
import type { DocumentDetail, SectionStatus } from "@/lib/types";

type Ctx = {
  doc: DocumentDetail;
  /** Re-fetch the document (section statuses) now. */
  reload: () => void;
  /** Optimistically mark a section while a request is in flight. */
  setStatus: (sectionId: string, status: SectionStatus) => void;
};

export const DocCtx = createContext<Ctx | null>(null);

export function useDoc(): Ctx {
  const ctx = useContext(DocCtx);
  if (!ctx) throw new Error("useDoc must be used inside DocShell");
  return ctx;
}
