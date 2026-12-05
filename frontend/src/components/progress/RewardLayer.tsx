"use client";

import { useEffect, useMemo, useState } from "react";
import type { Badge, ReportResult } from "@/lib/api/progress";
import LevelUp from "./LevelUp";
import UnlockAnimation from "./UnlockAnimation";
import XpToast from "./XpToast";
import "./progress.css";

type Step = "xp" | "badge" | "unlock" | "level";

function BadgeToast({ badges, onDone }: { badges: Badge[]; onDone: () => void }) {
  useEffect(() => { const t = setTimeout(onDone, 3200); return () => clearTimeout(t); }, [badges, onDone]);
  return (
    <div role="status" aria-live="polite" className="zs-pop fixed bottom-5 left-5 z-50 max-w-xs rounded-2xl border border-amber-300 bg-white px-4 py-3 shadow-lg">
      <p className="text-xs font-bold uppercase tracking-wide text-amber-700">New badge{badges.length > 1 ? "s" : ""}</p>
      {badges.map((b) => <p key={b.id} className="font-bold">{b.title} <span className="font-normal text-muted">{b.description}</span></p>)}
    </div>
  );
}

/** Drop-in: plays one `report()` result as a short sequence: XP toast, badges, unlocks, level-up. */
export default function RewardLayer({ result, titles = {}, onOpenSection, onClear }: {
  result: ReportResult | null; titles?: Record<string, string>; onOpenSection?: (sid: string) => void; onClear?: () => void;
}) {
  const steps = useMemo<Step[]>(() => {
    if (!result) return [];
    const s: Step[] = [];
    if (result.xp_gained > 0) s.push("xp");
    if (result.badges.length) s.push("badge");
    if (result.unlocked.length) s.push("unlock");
    if (result.level_up) s.push("level");
    return s;
  }, [result]);
  const [pos, setPos] = useState<{ result: ReportResult | null; index: number }>({ result, index: 0 });
  const index = pos.result === result ? pos.index : 0; // a new result restarts the sequence
  const setIndex = (i: number) => setPos({ result, index: i });
  if (!result || index >= steps.length) return null;
  const advance = () => { if (index + 1 >= steps.length) onClear?.(); setIndex(index + 1); };
  switch (steps[index]) {
    case "xp": return <XpToast amount={result.xp_gained} breakdown={result.xp_breakdown} onDone={advance} />;
    case "badge": return <BadgeToast badges={result.badges} onDone={advance} />;
    case "unlock": return <UnlockAnimation sections={result.unlocked.map((id) => ({ id, title: titles[id] ?? id }))} onOpen={onOpenSection} onDone={advance} />;
    case "level": return <LevelUp level={result.level} onClose={advance} />;
  }
}
