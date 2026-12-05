import Link from "next/link";

/** Page chrome for knowledge pages: same blue/white header as the landing page. */
export default function KnowledgeShell({ children, wide = false }: { children: React.ReactNode; wide?: boolean }) {
  return (
    <>
      <nav aria-label="Knowledge" className="sticky top-0 z-10 border-b border-line bg-white">
        <div className="wrap flex h-16 items-center gap-8">
          <Link href="/" className="text-2xl text-brand">
            <strong className="font-extrabold">zoomerspan</strong> <span className="font-light">for learners</span>
          </Link>
          <div className="flex gap-6 text-muted">
            <Link href="/search" className="hover:text-brand">Search</Link>
            <Link href="/graph/energy-demo" className="hover:text-brand">Concept map</Link>
          </div>
          <Link href="/#start" className="btn btn-primary ml-auto hidden sm:inline-block">Start Learning</Link>
        </div>
      </nav>
      <main id="main-content" className={`wrap py-8 ${wide ? "" : "max-w-5xl"}`}>{children}</main>
    </>
  );
}
