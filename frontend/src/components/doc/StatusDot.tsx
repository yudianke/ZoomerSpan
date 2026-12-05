import type { SectionStatus } from "@/lib/types";
import { STATUS_LABEL } from "@/lib/sections";

const STYLE: Record<SectionStatus, string> = {
  none: "bg-line",
  generating: "bg-amber-400 animate-pulse",
  ready: "bg-green-500",
  error: "bg-red-500",
};

export default function StatusDot({ status = "none", withLabel = false }: { status?: SectionStatus; withLabel?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5" title={STATUS_LABEL[status]}>
      <span aria-hidden className={`inline-block size-2.5 rounded-full ${STYLE[status]}`} />
      <span className={withLabel ? "text-xs" : "sr-only"}>{STATUS_LABEL[status]}</span>
    </span>
  );
}
