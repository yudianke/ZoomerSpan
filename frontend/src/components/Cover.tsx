"use client";
import { useState } from "react";
import { mediaUrl } from "@/lib/api";
import { log } from "@/lib/log";

// Cover art. With `src` (the document's real cover from the backend) it shows that picture, lazy-loaded, over the
// cover's main colour so the card never flashes empty. Without one, or when the picture fails to load, it falls back
// to generated art: a hue from the title and a big initial.
const hash = (s: string) => [...s].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

type Props = { title: string; src?: string | null; color?: string | null; className?: string; eager?: boolean };

export default function Cover({ title, src, color, className = "", eager = false }: Props) {
  // Load state is tied to the src it was measured for, so a new src starts again at "loading".
  const [seen, setSeen] = useState<{ src?: string | null; value: "ready" | "failed" }>();
  const state = seen && seen.src === src ? seen.value : "loading";
  const settle = (value: "ready" | "failed") => setSeen({ src, value });
  const base = `relative aspect-3/4 overflow-hidden rounded-xl shadow-md ${className}`;

  if (src && state !== "failed") {
    return (
      <div className={base} style={{ backgroundColor: color ?? "var(--color-soft, #e5e7eb)" }} data-cover="image">
        {/* eslint-disable-next-line @next/next/no-img-element -- backend-served thumbnail, cached by the browser */}
        <img
          src={mediaUrl(src)}
          alt={title}
          loading={eager ? "eager" : "lazy"}
          decoding="async"
          draggable={false}
          ref={(img) => { if (state === "loading" && img?.complete && img.naturalWidth > 0) settle("ready"); }}  // already cached before hydration
          onLoad={() => settle("ready")}
          onError={() => { log("cover failed to load", src); settle("failed"); }}
          className={`h-full w-full object-cover transition-opacity duration-300 ${state === "ready" ? "opacity-100" : "opacity-0"}`}
        />
      </div>
    );
  }
  const h = hash(title) % 360;
  return (
    <div
      role="img"
      aria-label={`Cover of ${title}`}
      className={`${base} flex items-end p-3 text-white`}
      style={{ background: `linear-gradient(145deg, hsl(${h} 70% 38%), hsl(${(h + 50) % 360} 65% 22%))` }}
      data-cover="generated"
    >
      <span aria-hidden className="absolute -top-2 right-2 text-8xl font-extrabold opacity-20">{title.trim().charAt(0).toUpperCase()}</span>
      <span className="relative line-clamp-4 text-lg font-extrabold leading-tight">{title}</span>
    </div>
  );
}
