import { Suspense } from "react";
import ReaderShell from "@/components/doc/ReaderShell";
import SectionBoundary from "@/components/SectionBoundary";
import ReadPage from "@/components/reader/ReadPage";

export default function ReadRoute() {
  return (
    <Suspense fallback={null}>
      <ReaderShell>
        <SectionBoundary name="read-page"><ReadPage /></SectionBoundary>
      </ReaderShell>
    </Suspense>
  );
}
