"use client";

import { useEffect, useRef, useState } from "react";
import { pageImageUrl } from "@/lib/api/pages";

const ITEM_H = 148; // px per thumbnail row, fixed so we can window the list
const OVERSCAN = 3; // rows rendered beyond the visible area on each side

type Props = { documentId: string; count: number; page: number; onSelect: (n: number) => void };

/** Windowed thumbnail strip: only the rows near the viewport are in the DOM, however many pages. */
export default function Thumbnails({ documentId, count, page, onSelect }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState(0);
  const [vh, setVh] = useState(600);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Never trust an unbounded container: cap at the window height so rows stay windowed.
    const ro = new ResizeObserver(() => setVh(Math.min(el.clientHeight, window.innerHeight)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Keep the active thumbnail visible.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const y = (page - 1) * ITEM_H;
    if (y < el.scrollTop + 8 || y + ITEM_H > el.scrollTop + el.clientHeight - 8) {
      el.scrollTop = Math.max(0, y - el.clientHeight / 2 + ITEM_H / 2);
    }
  }, [page]);

  const first = Math.max(0, Math.floor(top / ITEM_H) - OVERSCAN);
  const last = Math.min(count, Math.ceil((top + vh) / ITEM_H) + OVERSCAN);
  const items = [];
  for (let i = first; i < last; i++) {
    const n = i + 1;
    items.push(
      <button
        key={n}
        type="button"
        onClick={() => onSelect(n)}
        aria-label={`Go to page ${n}`}
        aria-current={n === page ? "page" : undefined}
        className={`absolute left-2 right-2 flex flex-col items-center gap-1 rounded-lg p-1 ${
          n === page ? "bg-sky ring-2 ring-brand" : "hover:bg-soft"
        }`}
        style={{ top: i * ITEM_H, height: ITEM_H - 6 }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- backend thumbnails */}
        <img
          src={pageImageUrl(documentId, n, 0.5)}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          className="min-h-0 w-full flex-1 rounded border border-line bg-soft object-contain"
        />
        <span className={`text-xs ${n === page ? "font-bold text-brand" : "text-muted"}`}>{n}</span>
      </button>,
    );
  }

  return (
    <div
      ref={ref}
      onScroll={(e) => setTop(e.currentTarget.scrollTop)}
      className="absolute inset-0 overflow-y-auto overscroll-contain"
      aria-label="Page thumbnails"
      data-testid="pr-thumbs"
    >
      <div className="relative" style={{ height: count * ITEM_H }}>
        {items}
      </div>
    </div>
  );
}
