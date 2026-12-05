import { Suspense } from "react";
import ReaderShell from "@/components/doc/ReaderShell";
import ReadPage from "@/components/reader/ReadPage";

export default function ReadRoute() {
  return (
    <Suspense fallback={null}>
      <ReaderShell>
        <ReadPage />
      </ReaderShell>
    </Suspense>
  );
}
