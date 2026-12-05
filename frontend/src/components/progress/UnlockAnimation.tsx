"use client";

import { useEffect } from "react";
import { LockIcon } from "./icons";
import "./progress.css";

/** Banner announcing newly unlocked lessons: the padlock pops open. */
export default function UnlockAnimation({ sections, onDone, onOpen, duration = 4000 }: {
  sections: { id: string; title: string }[]; onDone?: () => void; onOpen?: (sectionId: string) => void; duration?: number;
}) {
  useEffect(() => {
    const t = setTimeout(() => onDone?.(), duration);
    return () => clearTimeout(t);
  }, [sections, duration, onDone]);
  if (!sections.length) return null;
  const first = sections[0];
  return (
    <div role="status" aria-live="polite" className="zs-rise fixed bottom-5 left-1/2 z-50 flex w-[min(92vw,26rem)] -translate-x-1/2 items-center gap-3 rounded-2xl border border-emerald-300 bg-white px-4 py-3 shadow-lg">
      <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-emerald-700"><LockIcon open size={22} /></span>
      <div className="min-w-0 flex-1">
        <p className="font-bold">{sections.length > 1 ? `${sections.length} lessons unlocked` : "Lesson unlocked"}</p>
        <p className="truncate text-sm text-muted">{first.title}</p>
      </div>
      {onOpen && <button type="button" className="btn btn-outline !px-3 !py-1.5 text-sm" onClick={() => onOpen(first.id)}>Open</button>}
    </div>
  );
}
