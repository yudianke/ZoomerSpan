"use client";

import { useEffect } from "react";
import { BoltIcon } from "./icons";
import "./progress.css";

const LABEL: Record<string, string> = { read: "Finished reading", quiz_passed: "Quiz passed", first_perfect: "Perfect score", combo: "Combo", module: "Module cleared" };

/** Small corner toast. Auto-dismisses; never blocks reading. */
export default function XpToast({ amount, breakdown, onDone, duration = 2800 }: {
  amount: number; breakdown?: { kind: string; xp: number }[]; onDone?: () => void; duration?: number;
}) {
  useEffect(() => {
    const t = setTimeout(() => onDone?.(), duration);
    return () => clearTimeout(t);
  }, [amount, duration, onDone]);
  if (amount <= 0) return null;
  return (
    <div role="status" aria-live="polite" className="zs-pop pointer-events-none fixed bottom-5 right-5 z-50 rounded-2xl border border-brand/30 bg-white px-4 py-3 shadow-lg">
      <p className="flex items-center gap-2 text-xl font-extrabold text-brand"><BoltIcon size={20} />+{amount} XP</p>
      {breakdown && breakdown.length > 1 && (
        <ul className="mt-1 text-xs text-muted">
          {breakdown.map((b) => <li key={b.kind}>{LABEL[b.kind] ?? b.kind} +{b.xp}</li>)}
        </ul>
      )}
    </div>
  );
}
