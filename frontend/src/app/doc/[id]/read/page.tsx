import { Suspense } from "react";
import ReaderShell from "@/components/doc/ReaderShell";
import ReadPage from "@/components/reader/ReadPage";

// The original reader also waits for the client document provider.
export const instant = false;

export default function ReadRoute() {
  return (
    <Suspense fallback={null}>
      <ReaderShell>
        <ReadPage />
      </ReaderShell>
    </Suspense>
  );
}
