import Link from "next/link";
import { ReadingSettings } from "./a11y";
import ModeBadge from "./ModeBadge";

export default function Header() {
  return (
    <>
      <aside aria-label="Mission" className="bg-ink text-sm text-white">
        <p className="wrap py-2">Built for UN Sustainable Development Goal 4: Quality Education</p>
      </aside>
      <header className="sticky top-0 z-30 border-b border-line bg-white">
        <div className="wrap flex h-18 items-center gap-6">
          <Link href="/" className="text-2xl text-brand">
            <strong className="font-extrabold">zoomerspan</strong> <span className="font-light max-sm:hidden">for learners</span>
          </Link>
          <nav aria-label="Main" className="flex gap-5 text-muted">
            <Link href="/" className="font-bold hover:text-brand">Library</Link>
            <Link href="/search" className="font-bold hover:text-brand">Search</Link>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <ModeBadge />
            <ReadingSettings />
            <Link href="/library#upload" className="btn btn-primary max-sm:px-3">Upload</Link>
          </div>
        </div>
      </header>
    </>
  );
}
