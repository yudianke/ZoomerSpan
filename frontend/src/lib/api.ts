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
export const mediaUrl = (url: string) => new URL(url, API_URL).href;
