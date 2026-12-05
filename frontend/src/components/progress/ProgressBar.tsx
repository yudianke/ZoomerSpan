import "./progress.css";

type Props = {
  /** 0-100. Or pass completed/total. */
  percent?: number;
  completed?: number;
  total?: number;
  label?: string;
  /** "work" for the whole document, "module" for a module row. */
  size?: "work" | "module";
  showCount?: boolean;
};

export default function ProgressBar({ percent, completed, total, label, size = "module", showCount = true }: Props) {
  const pct = Math.max(0, Math.min(100, percent ?? (total ? (100 * (completed ?? 0)) / total : 0)));
  const done = pct >= 100;
  const height = size === "work" ? "h-3" : "h-2";
  return (
    <div className="w-full">
      {(label || showCount) && (
        <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
          <span className={size === "work" ? "font-bold" : "text-muted"}>{label}</span>
          {showCount && (
            <span className="tabular-nums text-muted">
              {total !== undefined ? `${completed ?? 0}/${total} lessons` : `${Math.round(pct)}%`}
            </span>
          )}
        </div>
      )}
      <div role="progressbar" aria-label={label ?? "Progress"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}
        className={`${height} w-full overflow-hidden rounded-full bg-line`}>
        <div className={`zs-bar-fill ${height} rounded-full ${done ? "bg-emerald-500" : "bg-brand"}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
