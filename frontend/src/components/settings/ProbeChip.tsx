import type { ProbeResult } from "@/lib/settings-api";

const LOOK: Record<ProbeResult["status"], { label: string; cls: string }> = {
  ok: { label: "Connected", cls: "bg-green-100 text-green-900" },
  warning: { label: "Check model", cls: "bg-amber-100 text-amber-900" },
  error: { label: "Failed", cls: "bg-red-100 text-red-900" },
  skipped: { label: "Not used", cls: "bg-soft text-muted" },
};

export default function ProbeChip({ result }: { result: ProbeResult }) {
  const look = LOOK[result.status];
  return (
    <span className={`rounded-full px-3 py-1 text-sm font-bold ${look.cls}`} title={result.detail}>
      {look.label}
      {result.latency_ms !== null && ` · ${result.latency_ms} ms`}
      {result.status === "ok" && <span className="font-normal"> · {result.detail}</span>}
    </span>
  );
}
