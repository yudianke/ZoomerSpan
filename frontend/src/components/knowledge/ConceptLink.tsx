import Link from "next/link";

/** Inline link to a concept's wiki page. Embed in the comic reader next to a term. */
export default function ConceptLink({ id, name, className = "" }: { id: string; name: string; className?: string }) {
  return (
    <Link
      href={`/wiki/${encodeURIComponent(id)}`}
      onClick={() => console.info("[zs] concept link click", id)}
      className={`rounded-full border border-line bg-sky px-2.5 py-0.5 text-sm font-semibold text-brand hover:bg-white hover:underline ${className}`}
    >
      {name}
    </Link>
  );
}
