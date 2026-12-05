// Mirrors backend/app/schemas.py (public DTOs). See docs/API_CONTRACT.md.
export type UploadResponse = { document_id: string; title: string; page_count: number; truncated: boolean };
export type Concept = { id: string; name: string; explanation: string; source_page: number; source_excerpt: string };
export type Character = { id: string; name: string; description: string };
export type Panel = {
  id: string;
  scene: string;
  dialogue: { speaker: string; text: string }[];
  image_url: string | null;
  /** How this panel's art was made; "placeholder" means a hand-drawn SVG sketch. */
  visual_mode?: "live" | "cached" | "placeholder" | null;
  alt_text: string;
  concept_ids: string[];
  /** Citation into the original document (zs-story); absent on older chapters. */
  source?: { page: number; section_id?: string; quote?: string } | null;
  /** Further passages the panel draws on. */
  sources?: { page: number; section_id?: string; quote?: string }[];
  /** Key terms shown in bold in the text version. */
  emphasis?: string[];
  role?: "pretraining" | "teach" | "summary" | null;
  /** Position in the 4-koma strip: ki (setup), sho (develop), ten (twist), ketsu (conclusion). */
  arc_beat?: "ki" | "sho" | "ten" | "ketsu" | null;
  /** Four-panel strip this panel belongs to (when the backend groups panels into strips). */
  strip_id?: string | null;
  beat?: string | null;
  /** The dialogue could not be verified: the panel shows only the textbook quote (speaker "Textbook"). */
  quote_only?: boolean;
  /** Unresolved validation notes for this panel (developer view, `?debug=1`). */
  issues?: string[];
};
/** A named group of panels (a teaching segment). */
export type Segment = { id: string; title?: string; concept_ids?: string[]; panel_ids: string[] };
/** A four-panel (yonkoma) strip: one vertical column of up to 4 panels. */
export type Strip = { id: string; title?: string; concept_ids?: string[]; panel_ids: string[] };
/** Where a lesson sits in the series story (GET chapter `arc`). */
export type Arc = {
  module_arc_title: string;
  beat_summary: string;
  hook: string;
  planted_foreshadowing?: string[];
  resolved_foreshadowing?: string[];
  character_growth?: string[];
};
/** GET /api/documents/{id}/story: the public series story bible. */
export type StoryOut = {
  status: "none" | "ready";
  logline: string;
  protagonist_goal: string;
  central_conflict: string;
  modules: { module_id: string; arc_title: string; summary: string; started: boolean }[];
  characters: { name: string; role: string; start: string; latest_growth: string }[];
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
  validation: { status: "passed" | "warnings" | "failed" | "not_run"; notes: string[] };
  generation_mode: "live" | "demo";
  /** "partial": some panels are real art, the rest sketches. */
  visual_mode: "live" | "cached" | "placeholder" | "partial";
  segments?: Segment[];
  /** Four-panel strips; absent until the story agent emits them (the reader then cuts `panels` into groups of 4). */
  strips?: Strip[];
  story_summary?: string | null;
  arc?: Arc | null;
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
export type DocSummary = { id: string; title: string; page_count: number; created_at: string; section_count: number;
  /** Real cover from the PDF (backend GET /api/documents/{id}/cover); null/absent = use the generated cover. */
  cover_url?: string | null; cover_color?: string | null;
  /** Set when the learner removed the document from the shelf (backend soft delete); null/absent = on the shelf. */
  archived_at?: string | null };
export type DocumentDetail = {
  id: string;
  title: string;
  page_count: number;
  status?: string;
  created_at?: string;
  cover_url?: string | null;
  cover_color?: string | null;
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
