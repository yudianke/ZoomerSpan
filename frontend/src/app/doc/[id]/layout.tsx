import { Suspense } from "react";
import { MiniPlayer } from "@/components/audio";
import DocProvider from "@/components/doc/DocProvider";

export default function DocLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div aria-busy="true" className="wrap my-10"><div className="card h-64 animate-pulse bg-soft" /></div>}>
      <main id="main-content"><DocProvider>{children}</DocProvider></main>
      <MiniPlayer />
    </Suspense>
  );
}
