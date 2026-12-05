import { Suspense } from "react";
import ReaderShell from "@/components/doc/ReaderShell";
import OriginalReader from "@/components/reader/OriginalReader";

// Mount point for the original-text reader. zs-page-reader's <PageReader> replaces OriginalReader here once merged.
export default function ReadPage() {
  return (
    <Suspense fallback={null}>
      <ReaderShell>
        <OriginalReader />
      </ReaderShell>
    </Suspense>
  );
}
