"use client";

import { useCallback, useEffect, useState } from "react";
import { cancelJob, getJob, panelUrl, retryJob, STEP_LABEL, STEPS, type Job } from "@/lib/jobs";
import { useT } from "@/i18n/useI18n";
import { log, logError } from "@/lib/log";
import type { SectionChapter } from "@/lib/types";
import DraftStrip from "./DraftStrip";

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

const POLL_MS = 1500;

/** Step progress, already-drawn panels, cancel and retry for one generation job. */
export default function JobProgress({ jobId, onDone, onStopped }: { jobId: string; onDone: (chapter: SectionChapter | null) => void; onStopped: () => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0);
  const t = useT();
  const [elapsed, setElapsed] = useState(0);
  const [finished, setFinished] = useState<{ chapter: SectionChapter | null } | null>(null);
  useEffect(() => {
    const t0 = Date.now();
    const timer = setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [jobId, round]);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const j = await getJob(jobId);
        if (!live) return;
        setJob(j);
        setError("");
        if (j.status === "succeeded") {
          log("job done", jobId);
          // Someone is reading the draft: do not yank the page away, let them open the finished comic.
          if (j.partial?.draft_panels?.length) { setFinished({ chapter: j.result ?? null }); return; }
          return onDone(j.result ?? null);
        }
        if (j.status === "cancelled") return onStopped();
        if (j.status === "failed" || j.status === "interrupted") return; // wait for the user's retry
      } catch (e) {
        logError("job poll failed", jobId, e);
        if (live) setError(e instanceof Error ? e.message : "Could not read job status.");
      }
      timer = setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => { live = false; clearTimeout(timer); };
  }, [jobId, onDone, onStopped, round]);

  const act = useCallback(async (fn: (id: string) => Promise<Job>) => {
    setBusy(true);
    try {
      setJob(await fn(jobId));
      setRound((r) => r + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }, [jobId]);

  const step = job?.progress?.step;
  const percent = job?.progress?.percent ?? 0;
  const failed = job?.status === "failed" || job?.status === "interrupted";
  const panels = Object.entries(job?.partial?.panels ?? {});
  const draft = job?.partial?.draft_panels ?? [];

  return (
    <div role="status" className="card mt-4 p-6">
      <p className="text-xl font-bold">{failed ? "Generation stopped" : job?.status === "retrying" ? "Trying again…" : "Drawing your comic…"}</p>
      <p className="mt-1 text-muted">{job?.progress?.message ?? (job ? STEP_LABEL[step ?? ""] : "Starting…")}</p>
      <div role="progressbar" aria-label="Generation progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)} className="mt-3 h-2.5 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-brand transition-all duration-500" style={{ width: `${Math.max(5, percent)}%` }} />
      </div>
      <ol className="mt-3 flex flex-wrap gap-2 text-sm">
        {STEPS.map((s) => {
          const at = STEPS.indexOf(step as (typeof STEPS)[number]);
          const state = at < 0 ? "todo" : STEPS.indexOf(s) < at ? "done" : s === step ? "now" : "todo";
          return <li key={s} aria-current={state === "now" ? "step" : undefined} className={`rounded-full px-3 py-1 font-bold ${state === "done" ? "bg-green-100 text-green-900" : state === "now" ? "bg-sky text-brand" : "bg-soft text-muted"}`}>{state === "done" ? "✓ " : ""}{STEP_LABEL[s]}</li>;
        })}
      </ol>
      <p className="mt-3 text-sm text-muted">{failed || finished ? "" : t("job.wait", { time: fmt(elapsed) })}</p>
      {draft.length > 0 && <DraftStrip panels={draft} images={job?.partial?.panels ?? {}} />}
      {draft.length === 0 && panels.length > 0 && (
        <ul aria-label="Panels drawn so far" className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {panels.map(([pid, url]) => (
            <li key={pid}>
              {/* eslint-disable-next-line @next/next/no-img-element -- partial panel from the backend media dir */}
              <img src={panelUrl(url)} alt={`Panel ${pid} drawn so far`} className="w-full rounded-lg border border-line" />
            </li>
          ))}
        </ul>
      )}
      {finished && (
        <div role="status" className="mt-4 rounded-xl border-2 border-green-600 bg-green-50 p-4">
          <p className="font-bold text-green-900">{t("job.finished")}</p>
          <button type="button" onClick={() => onDone(finished.chapter)} className="btn btn-primary mt-2">{t("job.open")}</button>
        </div>
      )}
      {(failed || error) && <p role="alert" className="mt-3 font-bold text-red-800">{job?.error?.message ?? error} </p>}
      <div className="mt-4 flex flex-wrap gap-3">
        {failed ? (
          <button type="button" disabled={busy} onClick={() => act(retryJob)} className="btn btn-primary">Retry</button>
        ) : !finished && (
          <button type="button" disabled={busy} onClick={() => act(cancelJob)} className="btn btn-outline">Cancel</button>
        )}
      </div>
    </div>
  );
}
