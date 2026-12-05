import T from "@/i18n/T";

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <main id="main-content">{children}</main>
      <footer className="border-t border-line bg-soft py-6 text-sm text-muted">
        <p className="wrap"><T k="site.footer" /></p>
      </footer>
    </>
  );
}
