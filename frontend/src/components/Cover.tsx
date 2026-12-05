// Generated cover art: a hue from the title, big initial. Real covers can replace it once the backend serves one.
const hash = (s: string) => [...s].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

export default function Cover({ title, className = "" }: { title: string; className?: string }) {
  const h = hash(title) % 360;
  return (
    <div
      role="img"
      aria-label={`Cover of ${title}`}
      className={`relative flex aspect-3/4 items-end overflow-hidden rounded-xl p-3 text-white shadow-md ${className}`}
      style={{ background: `linear-gradient(145deg, hsl(${h} 70% 38%), hsl(${(h + 50) % 360} 65% 22%))` }}
    >
      <span aria-hidden className="absolute -top-2 right-2 text-8xl font-extrabold opacity-20">{title.trim().charAt(0).toUpperCase()}</span>
      <span className="relative line-clamp-4 text-lg font-extrabold leading-tight">{title}</span>
    </div>
  );
}
