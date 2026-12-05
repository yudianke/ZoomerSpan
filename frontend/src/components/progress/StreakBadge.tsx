import type { StreakInfo } from "@/lib/api/progress";
import { FlameIcon } from "./icons";
import "./progress.css";

/** Streak chip. Copy is always encouraging; a broken streak is a fresh start, never a failure. */
export function streakMessage(days: number, status: StreakInfo["status"], freezes = 0): string {
  switch (status) {
    case "active": return `${days}-day streak. See you tomorrow!`;
    case "at_risk": return `Finish one lesson today to keep your ${days}-day streak going.`;
    case "freeze_ready": return `A streak freeze has you covered. One lesson keeps your ${days} days.`;
    case "restart": return "Fresh start: one lesson begins a new streak.";
    default: return freezes ? "Finish a lesson to start a streak." : "Finish a lesson to start a streak.";
  }
}

export default function StreakBadge({ days, status = "active", freezes = 0, showMessage = false }: {
  days: number; status?: StreakInfo["status"]; freezes?: number; showMessage?: boolean;
}) {
  const lit = days > 0;
  const message = streakMessage(days, status, freezes);
  return (
    <span className="zs-has-tip relative inline-flex items-center gap-2" tabIndex={0} aria-label={`${days} day streak. ${message}`}>
      <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-bold ${lit ? "border-orange-300 bg-orange-50 text-orange-700" : "border-line bg-soft text-muted"}`}>
        <FlameIcon size={16} />{days}
        {freezes > 0 && <span className="ml-1 rounded-full bg-sky px-1.5 text-xs text-brand" title="Streak freezes: cover a missed day automatically">❄ {freezes}</span>}
      </span>
      {showMessage ? <span className="text-sm text-muted">{message}</span> : <span role="tooltip" className="zs-tip">{message}</span>}
    </span>
  );
}
