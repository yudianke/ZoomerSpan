import type { AnswerResponse, Chapter, UploadResponse } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function request<T>(path: string, init: RequestInit): Promise<T> {
  const started = performance.now();
  let res: Response;
  try {
    res = await fetch(API_URL + path, { credentials: "include", ...init });
  } catch (error) {
    console.error("[zs] network error", path, error);
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  console.info(`[zs] ${init.method ?? "GET"} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) throw new ApiError(body?.detail ?? `Request failed (${res.status}).`, res.status);
  return body as T;
}

export const json = (data: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export function upload(file: File) {
  const form = new FormData();
  form.append("file", file);
  return request<UploadResponse>("/api/upload", { method: "POST", body: form });
}

export const generate = (document_id: string, genre: string, difficulty: string) =>
  request<Chapter>("/api/generate", json({ document_id, genre, difficulty }));

export const answer = (chapter_id: string, quiz_id: string, selected_index: number) =>
  request<AnswerResponse>("/api/answer", json({ chapter_id, quiz_id, selected_index }));

// Image URLs are relative to the backend, not to this app.
// API_URL may be "" (same-origin proxy deployment), where `new URL(url, "")` throws "Invalid base URL"
// and white-screens the page. Fall back to plain string joining whenever the base is not absolute.
export function resolveApiUrl(url: string): string {
  if (!url) return url;
  if (/^(https?:|data:|blob:)/i.test(url)) return url;
  try {
    if (/^https?:\/\//i.test(API_URL)) return new URL(url, API_URL).href;
  } catch (e) {
    console.error("[zs] resolveApiUrl failed", { url, API_URL, e });
  }
  const base = API_URL.replace(/\/+$/, "");
  const joined = url.startsWith("/") ? base + url : `${base}/${url}`;
  // Same-origin deployment: make it absolute in the browser, keep it relative during SSR.
  if (typeof window === "undefined") return joined;
  try {
    return new URL(joined, window.location.origin).href;
  } catch (e) {
    console.error("[zs] resolveApiUrl origin join failed", { joined, e });
    return joined;
  }
}
export const mediaUrl = (url: string) => resolveApiUrl(url);
