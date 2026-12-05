// Document-library API client. Real calls follow the contract; mock mode is chosen by lib/mode.ts.
import { API_URL, answer as realAnswer, ApiError, json, mediaUrl, request } from "./api";
import { getLearnerId } from "./api/progress";
import { log } from "./log";
import * as mock from "./mock/backend";
import { getMode, modeSnapshot } from "./mode";
import type {
  AnswerResponse, Chapter, DocSummary, DocumentDetail, GeneratePrefs, GenerateResult, PageData, SectionChapter, SectionStatus, StoryOut,
} from "./types";

const base = (id: string) => `/api/documents/${encodeURIComponent(id)}`;

// Same identity header as the progress API, so an anonymous learner's own uploads are the ones they may manage.
const who = (): HeadersInit => ({ "X-Learner-Id": getLearnerId() });

export async function listDocuments(archived = false): Promise<DocSummary[]> {
  if ((await getMode()) === "mock") return mock.listDocuments(archived);
  return request<DocSummary[]>(archived ? "/api/documents?archived=1" : "/api/documents", { headers: who() });
}

/** Remove from the shelf (soft delete: nothing is erased, restoreDocument brings it back). */
export async function archiveDocument(id: string): Promise<void> {
  log("archive document", id);
  if ((await getMode()) === "mock") return mock.manageDocument(id, { archived: true });
  await request<DocSummary>(base(id), { method: "DELETE", headers: who() });
}

export async function restoreDocument(id: string): Promise<void> {
  log("restore document", id);
  if ((await getMode()) === "mock") return mock.manageDocument(id, { archived: false });
  await request<DocSummary>(`${base(id)}/restore`, { method: "POST", headers: who() });
}

/** Rename; resolves with the title the backend stored (whitespace collapsed). */
export async function renameDocument(id: string, title: string): Promise<string> {
  log("rename document", id);
  if ((await getMode()) === "mock") { await mock.manageDocument(id, { title }); return title; }
  const out = await request<DocSummary>(base(id), { method: "PATCH", headers: { ...who(), "Content-Type": "application/json" }, body: JSON.stringify({ title }) });
  return out.title;
}

// The backend names the per-section generation state `generation`; the UI uses `status`.
const normalize = (d: DocumentDetail): DocumentDetail => ({
  ...d,
  sections: d.sections.map((s) => ({ ...s, status: s.status ?? (s as unknown as { generation?: SectionStatus }).generation ?? "none" })),
});

export async function getDocument(id: string): Promise<DocumentDetail> {
  return (await getMode()) === "mock" ? mock.getDocument(id) : normalize(await request<DocumentDetail>(base(id), {}));
}

export async function uploadDocument(file: File): Promise<DocumentDetail> {
  if ((await getMode()) === "mock") return mock.uploadDocument(file);
  const form = new FormData();
  form.append("file", file);
  return normalize(await request<DocumentDetail>("/api/documents", { method: "POST", body: form }));
}

const pageCache = new Map<string, Promise<PageData & { image?: string }>>();

export async function getPage(id: string, n: number): Promise<PageData & { image?: string }> {
  const key = `${id}:${n}`;
  let hit = pageCache.get(key);
  if (!hit) {
    hit = (async () => ((await getMode()) === "mock" ? mock.getPage(id, n) : request<PageData>(`${base(id)}/pages/${n}`, {})))();
    pageCache.set(key, hit);
    hit.catch(() => pageCache.delete(key)); // failed pages can be retried
    if (pageCache.size > 300) pageCache.delete(pageCache.keys().next().value!);
  }
  return hit;
}

const prefetched = new Set<string>();
export const pageImageSrc = (id: string, n: number, scale: number, mockImage?: string) =>
  mockImage ?? `${API_URL}${base(id)}/pages/${n}/image?scale=${scale}`;

/** Warm the page JSON and image of nearby pages so flipping is instant. */
export function prefetchPage(id: string, n: number, scale: number) {
  const key = `${id}:${n}:${scale}`;
  if (prefetched.has(key)) return;
  prefetched.add(key);
  getPage(id, n)
    .then((p) => {
      const img = new Image();
      img.src = pageImageSrc(id, n, scale, p.image);
    })
    .catch(() => prefetched.delete(key));
}

export const figureSrc = (figureId: string, url?: string) =>
  url ? (url.startsWith("data:") ? url : mediaUrl(url)) : modeSnapshot() === "mock" ? mock.figureUrl(figureId) : `${API_URL}/api/figures/${encodeURIComponent(figureId)}`;

const isChapter = (x: unknown): x is SectionChapter => !!x && typeof x === "object" && Array.isArray((x as Chapter).panels);

function toResult(body: unknown): GenerateResult {
  if (isChapter(body)) return { chapter: body, status: "ready" };
  const b = body as { status?: string; job_id?: string; chapter?: SectionChapter } | null;
  if (b?.chapter && isChapter(b.chapter)) return { chapter: b.chapter, status: "ready" };
  if (b?.status === "ready" || b?.status === "succeeded") return { chapter: null, status: "ready" };
  return { chapter: null, status: "generating", jobId: b?.job_id };
}

/** Start generating one section. Resolves with the chapter when the backend answers synchronously, else a status. */
export async function generateSection(id: string, sid: string, prefs: GeneratePrefs): Promise<GenerateResult> {
  log("generate section", id, sid, prefs);
  localStorage.setItem(`zs.prefs.${id}.${sid}`, JSON.stringify(prefs));
  if ((await getMode()) === "mock") return mock.generate(id, sid, prefs);
  return toResult(await request<unknown>(`${base(id)}/sections/${encodeURIComponent(sid)}/generate`, json(prefs)));
}

/** Latest generated chapter of a section, or null when none exists. The backend returns the newest version when no filters are given. */
export async function getSectionChapter(id: string, sid: string): Promise<SectionChapter | null> {
  if ((await getMode()) === "mock") return mock.getSectionChapter(id, sid);
  const url = `${base(id)}/sections/${encodeURIComponent(sid)}/generate`;
  const attempt = async (query = "") => {
    try {
      const body = await request<unknown>(url + query, {});
      return isChapter(body) ? body : null;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  };
  const latest = await attempt();
  if (latest) return latest;
  // Older backends only know exact (genre, difficulty) lookups: retry with the preferences this browser used.
  let prefs: GeneratePrefs | null = null;
  try { prefs = JSON.parse(localStorage.getItem(`zs.prefs.${id}.${sid}`) ?? "") as GeneratePrefs; } catch { /* none saved */ }
  if (!prefs) return null;
  log("chapter: latest lookup 404, retrying with saved prefs", id, sid, JSON.stringify(prefs));
  return attempt(`?${new URLSearchParams({ genre: prefs.genre, difficulty: prefs.difficulty })}`);
}

/** Series story bible (synopsis, module arc titles). null when the backend has none yet or is the in-browser mock. */
export async function getStory(id: string): Promise<StoryOut | null> {
  if ((await getMode()) === "mock") return null;
  try {
    const story = await request<StoryOut>(`${base(id)}/story`, {});
    return story.status === "ready" ? story : null;
  } catch (e) {
    log("story unavailable", id, e instanceof Error ? e.message : String(e));
    return null;
  }
}

export async function answerQuiz(chapterId: string, quizId: string, index: number): Promise<AnswerResponse> {
  return (await getMode()) === "mock" ? mock.answer(chapterId, index) : realAnswer(chapterId, quizId, index);
}
