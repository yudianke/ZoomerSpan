"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";

type Props = { src: string; caption?: string; label: string; page?: number; docId: string; onClose: () => void };

/** Modal view of one figure. Esc or the backdrop closes it; focus moves to the close button. */
export default function FigureViewer({ src, caption, label, page, docId, onClose }: Props) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div role="dialog" aria-modal="true" aria-label={label} className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className="card max-h-full w-full max-w-3xl overflow-auto p-4" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-xl font-bold">{label}</h2>
          <button ref={close} type="button" onClick={onClose} className="btn btn-outline px-3 py-1">Close</button>
        </div>
        {/* eslint-disable-next-line @next/next/no-img-element -- figure bytes come from the backend */}
        <img src={src} alt={caption ?? label} className="mx-auto mt-3 max-h-[70vh] max-w-full rounded-lg border border-line bg-white" />
        {caption && <p className="mt-2 text-sm text-muted">{caption}</p>}
        {page && (
          <Link href={`/doc/${docId}/read?page=${page}`} onClick={onClose} className="btn btn-primary mt-3">Go to page {page}</Link>
        )}
      </div>
    </div>
  );
}
