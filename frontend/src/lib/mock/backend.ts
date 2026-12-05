// Mock of the document API (contract in docs/API_CONTRACT.md + the task brief). Used when the real backend lacks
// /api/documents (NEXT_PUBLIC_MOCK_BACKEND=auto) or when it is forced on. State lives in localStorage.
import sample from "../sample-chapter.json";
import { log } from "../log";
import type {
  AnswerResponse, Chapter, DocSummary, DocumentDetail, GeneratePrefs, GenerateResult, PageData, Section, SectionChapter, SectionStatus,
} from "../types";
import { mockPage, pageImageUrl, figureDataUrl, figureLabel } from "./pages";

const KEY = "zs.mock.v1";
const PPC = 20; // pages per chapter in the big sample textbook
const GENERATE_MS = 4000;

type SectionState = { status: SectionStatus; readyAt?: number; prefs?: GeneratePrefs };
type Store = { docs: DocumentDetail[]; created: Record<string, string>; archived?: Record<string, string>; sections: Record<string, Record<string, SectionState>> };

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function buildBigDoc(): DocumentDetail {
  const sections: Section[] = [];
  const topics = ["Foundations", "Solar power", "Wind power", "Hydro and tidal", "Storage", "The grid", "Heat and cooling", "Transport", "Efficiency", "Economics", "Policy", "Outlook"];
  const subs = ["Overview", "Key quantities", "Worked example", "Technology", "Limits", "Case study", "Summary and exercises"];
  topics.forEach((t, c) => {
    const start = c * PPC + 1;
    sections.push({ id: `s${c + 1}`, title: `Chapter ${c + 1}. ${t}`, level: 1, page_start: start, page_end: start + PPC - 1, word_count: 4200, figure_ids: [] });
    subs.forEach((sub, k) => {
      const ps = start + Math.floor((k * PPC) / subs.length);
      const pe = start + Math.floor(((k + 1) * PPC) / subs.length) - 1;
      sections.push({ id: `s${c + 1}-${k + 1}`, title: `${c + 1}.${k + 1} ${sub}`, level: 2, page_start: ps, page_end: Math.max(ps, pe), word_count: 600 + ((c * 31 + k * 17) % 500), figure_ids: [] });
    });
  });
  return { id: "mock-energy-textbook", title: "Sustainable Energy Systems (sample textbook, mock)", page_count: topics.length * PPC, sections };
}

function load(): Store {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* fall through to a fresh store */ }
  const big = buildBigDoc();
  return { docs: [big], created: { [big.id]: "2026-12-05T12:00:00Z" }, sections: {} };
}
const save = (s: Store) => localStorage.setItem(KEY, JSON.stringify(s));

function statusOf(st: SectionState | undefined): SectionStatus {
  if (!st) return "none";
  if (st.status === "generating" && st.readyAt && Date.now() >= st.readyAt) return "ready";
  return st.status;
}

function detail(store: Store, id: string): DocumentDetail {
  const doc = store.docs.find((d) => d.id === id);
  if (!doc) throw Object.assign(new Error("Document not found."), { status: 404 });
  return { ...doc, created_at: store.created[id], sections: doc.sections.map((s) => ({ ...s, status: statusOf(store.sections[id]?.[s.id]) })) };
}

export async function listDocuments(archived = false): Promise<DocSummary[]> {
  await sleep(120);
  const s = load();
  return s.docs
    .filter((d) => !!s.archived?.[d.id] === archived)
    .map((d) => ({ id: d.id, title: d.title, page_count: d.page_count, created_at: s.created[d.id], section_count: d.sections.length, archived_at: s.archived?.[d.id] ?? null }));
}

/** Mock of DELETE / restore / PATCH: edits the stored shelf, deletes nothing. */
export async function manageDocument(id: string, change: { archived?: boolean; title?: string }): Promise<void> {
  await sleep(60);
  const s = load();
  const doc = s.docs.find((d) => d.id === id);
  if (!doc) throw Object.assign(new Error("Document not found."), { status: 404 });
  if (change.archived !== undefined) {
    s.archived = { ...s.archived };
    if (change.archived) s.archived[id] ??= new Date().toISOString();
    else delete s.archived[id];
  }
  if (change.title) doc.title = change.title;
  save(s);
}

export async function getDocument(id: string): Promise<DocumentDetail> {
  await sleep(80);
  return detail(load(), id);
}

export async function uploadDocument(file: File): Promise<DocumentDetail> {
  await sleep(900);
  const s = load();
  const id = `mock-${Date.now().toString(36)}`;
  const title = file.name.replace(/\.[^.]+$/, "") || "Untitled";
  const pages = 24;
  const names = ["Introduction", "Core ideas", "Worked examples", "Applications", "Review"];
  const sections: Section[] = names.map((n, i) => ({ id: `s${i + 1}`, title: `${i + 1}. ${n}`, level: 1, page_start: i * 5 + 1, page_end: i === 4 ? pages : i * 5 + 5, word_count: 800 + i * 90, figure_ids: [] }));
  s.docs.unshift({ id, title, page_count: pages, status: "ready", sections });
  s.created[id] = new Date().toISOString();
  save(s);
  log("mock upload", file.name, "->", id);
  return detail(s, id);
}

function pageHeading(doc: DocumentDetail, n: number) {
  let h = doc.title;
  for (const s of doc.sections) if (s.page_start <= n && s.page_end >= n) h = s.title;
  return h;
}

export async function getPage(id: string, n: number): Promise<PageData & { image: string }> {
  await sleep(60);
  const doc = detail(load(), id);
  if (n < 1 || n > doc.page_count) throw Object.assign(new Error("Page not found."), { status: 404 });
  const data = mockPage(id, n, pageHeading(doc, n), id === "mock-energy-textbook" ? PPC : 5);
  return { ...data, image: pageImageUrl(doc.title, n, data) };
}

export const figureUrl = (id: string) => figureDataUrl(id, `Figure ${figureLabel(id)}`);

function chapterFor(docId: string, sid: string, doc: DocumentDetail, variant = 0): SectionChapter {
  const sec = doc.sections.find((s) => s.id === sid)!;
  const c = structuredClone(sample) as unknown as Chapter;
  const title = variant ? `Another angle: ${sec.title}` : sec.title;
  c.chapter_id = `${docId}-${sid}-${variant}`;
  c.document_id = docId;
  c.title = title;
  c.concepts.forEach((k) => (k.source_page = sec.page_start));
  return { ...c, section_id: sid, source_pages: [sec.page_start, sec.page_end], figure_ids: sec.figure_ids };
}

export async function generate(docId: string, sid: string, prefs: GeneratePrefs): Promise<GenerateResult> {
  await sleep(150);
  const s = load();
  s.sections[docId] ??= {};
  s.sections[docId][sid] = { status: "generating", readyAt: Date.now() + GENERATE_MS, prefs };
  save(s);
  log("mock generate started", docId, sid, prefs);
  return { chapter: null, status: "generating" };
}

export async function getSectionChapter(docId: string, sid: string): Promise<SectionChapter | null> {
  await sleep(100);
  const doc = detail(load(), docId);
  const sec = doc.sections.find((x) => x.id === sid);
  return sec?.status === "ready" ? chapterFor(docId, sid, doc) : null;
}

export async function answer(chapterId: string, selected: number): Promise<AnswerResponse> {
  await sleep(500);
  const correct = selected === 1; // the sample quiz: 200 W x 4 h = 800 Wh
  const [docId, sid] = chapterId.split(/-(s[\d-]+)-\d$/);
  const doc = detail(load(), docId);
  return {
    correct,
    feedback: correct ? "Yes: E = P x t, so 200 W x 4 h = 800 Wh." : "Not quite. Multiply power by time: 200 W x 4 h = 800 Wh.",
    mastery: { concept_1: correct ? 1 : 0 },
    next_chapter: chapterFor(docId, sid, doc, 1),
  };
}
