import type { SectionStatus } from "@/lib/api/progress";
import { CheckIcon, DotIcon, LockIcon, PlayIcon } from "./icons";
import "./progress.css";

const LOOK: Record<SectionStatus, { label: string; cls: string; icon: React.ReactNode }> = {
  locked: { label: "Locked", cls: "border-line bg-soft text-muted", icon: <LockIcon size={14} /> },
  available: { label: "Ready", cls: "border-brand/30 bg-sky text-brand", icon: <PlayIcon size={12} /> },
  in_progress: { label: "In progress", cls: "border-amber-300 bg-amber-50 text-amber-800", icon: <DotIcon size={14} /> },
  completed: { label: "Done", cls: "border-emerald-300 bg-emerald-50 text-emerald-800", icon: <CheckIcon size={14} /> },
};

/** Status pill. Locked lessons show the unlock condition in a tooltip (hover and keyboard focus). */
export default function SectionStatusBadge({ status, hint, compact = false }: { status: SectionStatus; hint?: string | null; compact?: boolean }) {
  const look = LOOK[status];
  const tip = status === "locked" ? hint || "Finish the previous lesson to unlock this one." : null;
  return (
    <span
      className={`zs-has-tip relative inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold ${look.cls}`}
      tabIndex={tip ? 0 : undefined}
      aria-label={tip ? `${look.label}. ${tip}` : look.label}
    >
      {look.icon}
      {!compact && look.label}
      {tip && <span role="tooltip" className="zs-tip">{tip}</span>}
    </span>
  );
}
