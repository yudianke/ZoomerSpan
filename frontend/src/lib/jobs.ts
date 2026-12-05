// Background generation jobs (backend/app/jobs/README.md). Polling is enough; no SSE needed.
import { API_URL, json, mediaUrl, request } from "./api";
import type { SectionChapter } from "./types";

export type JobStatus = "queued" | "running" | "retrying" | "interrupted" | "succeeded" | "failed" | "cancelled";
/** Text-only panel emitted as soon as the story is written (before checks and art). */
export type DraftPanel = { id: string; scene: string; alt_text: string; dialogue: { speaker: string; text: string }[] };
export type Job = {
  id: string;
  status: JobStatus;
  progress?: { step?: string; current?: number; total?: number; message?: string; percent?: number } | null;
  partial?: { panels?: Record<string, string>; draft_panels?: DraftPanel[] } | null;
  result?: SectionChapter | null;
  error?: { message?: string } | null;
};

export const getJob = (id: string) => request<Job>(`/api/jobs/${encodeURIComponent(id)}`, {});
export const cancelJob = (id: string) => request<Job>(`/api/jobs/${encodeURIComponent(id)}/cancel`, json({}));
export const retryJob = (id: string) => request<Job>(`/api/jobs/${encodeURIComponent(id)}/retry`, json({}));
export const panelUrl = (path: string) => (path.startsWith("http") ? path : mediaUrl(path));
export const jobsBase = API_URL;

const key = (doc: string, sid: string) => `zs.job.${doc}.${sid}`;
export const rememberJob = (doc: string, sid: string, jobId: string | null) =>
  jobId ? localStorage.setItem(key(doc, sid), jobId) : localStorage.removeItem(key(doc, sid));
export const savedJob = (doc: string, sid: string) => localStorage.getItem(key(doc, sid));

export const STEPS = ["extract", "story", "validate", "visuals", "save"] as const;
export const STEP_LABEL: Record<string, string> = { extract: "Reading the source", story: "Writing the story", validate: "Checking the facts", visuals: "Drawing panels", save: "Saving" };
