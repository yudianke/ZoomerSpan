import { Suspense } from "react";
import SectionBoundary from "@/components/SectionBoundary";
import ComicSection from "@/components/comic/ComicSection";

export default function SectionPage() {
  return (
    <Suspense fallback={null}>
      <SectionBoundary name="comic-section"><ComicSection /></SectionBoundary>
    </Suspense>
  );
}
