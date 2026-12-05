// Mirrors backend/app/schemas.py (public DTOs). See docs/API_CONTRACT.md.
export type UploadResponse = { document_id: string; title: string; page_count: number; truncated: boolean };
export type Concept = { id: string; name: string; explanation: string; source_page: number; source_excerpt: string };
export type Character = { id: string; name: string; description: string };
export type Panel = {
  id: string;
  scene: string;
  dialogue: { speaker: string; text: string }[];
  image_url: string | null;
  alt_text: string;
  concept_ids: string[];
  /** Citation into the original document (zs-story); absent on older chapters. */
  source?: { page: number; section_id?: string; quote?: string } | null;
};
export type Quiz = { id: string; concept_id: string; question: string; options: string[] };
export type Chapter = {
  chapter_id: string;
  document_id: string;
  title: string;
  concepts: Concept[];
  characters: Character[];
  panels: Panel[];
  quiz: Quiz;
  validation: { status: "passed" | "failed" | "not_run"; notes: string[] };
  generation_mode: "live" | "demo";
  visual_mode: "live" | "cached" | "placeholder";
};
export type Mastery = Record<string, 0 | 1>;
export type AnswerResponse = { correct: boolean; feedback: string; mastery: Mastery; next_chapter: Chapter };

// Optional fields added by the quiz overhaul to /api/answer (old backends omit them).
export type AnswerSource = {
  concept_id?: string | null;
  explanation?: string | null;
  source_page?: number | null;
  section_id?: string | null;
  source_excerpt?: string | null;
  panel_id?: string | null;
};
// ---- Document library (contract: GET/POST /api/documents...) ----
export type SectionStatus = "none" | "generating" | "ready" | "error";
export type Section = {
  id: string;
  title: string;
  level: number;
  page_start: number;
  page_end: number;
  word_count: number;
  figure_ids: string[];
  status?: SectionStatus;
  error?: string | null;
  chapter_id?: string | null;
  job_id?: string | null;
};
export type DocSummary = { id: string; title: string; page_count: number; created_at: string; section_count: number };
export type DocumentDetail = {
  id: string;
  title: string;
  page_count: number;
  status?: string;
  created_at?: string;
  sections: Section[];
};
export type Bbox = [number, number, number, number];
export type PageBlock = { type: "heading" | "paragraph" | "caption"; text: string; bbox?: Bbox };
export type PageFigure = { id: string; bbox?: Bbox; caption?: string; url?: string };
export type PageReference = { text: string; target_figure_id: string };
export type PageData = { page: number; blocks: PageBlock[]; figures: PageFigure[]; references: PageReference[] };

/** Chapter generated for one section: the existing Chapter plus optional source links. */
export type SectionChapter = Chapter & {
  section_id?: string;
  source_pages?: number[];
  figure_ids?: string[];
};
export type GeneratePrefs = { genre: string; difficulty: string; output_language?: string; keep_terms_in_source_language?: boolean };
/** POST generate may answer with a chapter (synchronous) or just a status (asynchronous). */
export type GenerateResult = { chapter: SectionChapter | null; status: SectionStatus; jobId?: string };
