import { API_URL, mediaUrl } from "../api";

export type StyleId = "manga" | "manhwa" | "comic";

export type CastCharacter = {
  id: string;
  name: string;
  appearance: string;
  palette: string;
  personality: string;
  catchphrase: string;
  /** Relative backend URL of the reference portrait, if generated. */
  ref_url: string | null;
  ref_mode: "live" | "placeholder" | null;
  /** The look was edited after the portrait was made; regenerate it. */
  ref_stale: boolean;
};

export type Cast = {
  document_id: string;
  style: StyleId;
  genre: string;
  characters: CastCharacter[];
  /** True when portraits are drawn by the image model; false means hand-drawn sketch previews. */
  live_refs: boolean;
  styles: { id: StyleId; label: string; label_en: string }[];
  genres: { id: string; label: string }[];
};

export type CastUpdate = {
  style?: StyleId;
  genre?: string;
  characters?: Pick<CastCharacter, "id" | "name" | "appearance" | "palette" | "personality" | "catchphrase">[];
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const started = performance.now();
  let res: Response;
  try {
    res = await fetch(API_URL + path, init);
  } catch (error) {
    console.error("[cast] network error", path, error);
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  console.info(`[cast] ${init?.method ?? "GET"} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) throw new Error(body?.detail ?? `Request failed (${res.status}).`);
  return body as T;
}

const base = (id: string) => `/api/documents/${encodeURIComponent(id)}/cast`;
const send = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export const getCast = (documentId: string) => call<Cast>(base(documentId));
export const putCast = (documentId: string, update: CastUpdate) => call<Cast>(base(documentId), send("PUT", update));
/** Omit characterId to create every missing or stale portrait; pass it to redraw just that one. */
export const regenerateCast = (documentId: string, characterId?: string) =>
  call<Cast>(`${base(documentId)}/regenerate`, send("POST", characterId ? { character_id: characterId } : {}));

export const portraitUrl = (url: string) => mediaUrl(url);
