import { Suspense } from "react";
import ComicSection from "@/components/comic/ComicSection";

// These lesson pages depend on the client document provider finishing its load.
export const instant = false;

export default function SectionPage() {
  return (
    <Suspense fallback={null}>
      <ComicSection />
    </Suspense>
  );
}
