import { Suspense } from "react";
import ComicSection from "@/components/comic/ComicSection";

export default function SectionPage() {
  return (
    <Suspense fallback={null}>
      <ComicSection />
    </Suspense>
  );
}
