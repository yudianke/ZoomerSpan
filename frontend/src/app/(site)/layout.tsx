export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <main id="main-content">{children}</main>
      <footer className="border-t border-line bg-soft py-6 text-sm text-muted">
        <p className="wrap">ZoomerSpan · Turn textbooks into adventures · Hackathon project for UN SDG 4</p>
      </footer>
    </>
  );
}
