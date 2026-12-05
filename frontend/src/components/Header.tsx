type Props = { reading: boolean; onHome: () => void };

export default function Header({ reading, onHome }: Props) {
  return (
    <>
      <div className="bg-ink text-sm text-white">
        <p className="wrap py-2">Built for UN Sustainable Development Goal 4: Quality Education</p>
      </div>
      <header className="sticky top-0 z-10 border-b border-line bg-white">
        <div className="wrap flex h-18 items-center gap-8">
          <button type="button" onClick={onHome} className="text-2xl text-brand">
            <strong className="font-extrabold">zoomerspan</strong> <span className="font-light">for learners</span>
          </button>
          {!reading && (
            <nav className="hidden gap-6 text-muted md:flex">
              <a href="#why" className="hover:text-brand">Why ZoomerSpan</a>
              <a href="#start" className="hover:text-brand">Create a story</a>
              <a href="#faq" className="hover:text-brand">FAQ</a>
              <a href="/search" className="hover:text-brand">Search</a>
            </nav>
          )}
          <div className="ml-auto">
            {reading ? (
              <button type="button" onClick={onHome} className="btn btn-outline">New story</button>
            ) : (
              <a href="#start" className="btn btn-primary">Start Learning</a>
            )}
          </div>
        </div>
      </header>
    </>
  );
}
