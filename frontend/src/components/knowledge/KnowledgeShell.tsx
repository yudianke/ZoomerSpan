/** Content column for knowledge pages; the site Header comes from the root layout. */
export default function KnowledgeShell({ children, wide = false }: { children: React.ReactNode; wide?: boolean }) {
  return <main id="main-content" className={`wrap py-8 ${wide ? "" : "max-w-5xl"}`}>{children}</main>;
}
