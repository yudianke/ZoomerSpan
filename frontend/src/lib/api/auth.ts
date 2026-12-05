// Client for the optional account system (backend/app/auth). `auth_enabled: false` means the server runs anonymously:
// the UI then shows no account controls and everything keeps working through X-Learner-Id.
import { API_URL, ApiError } from "../api";
import { log, logError } from "../log";

export type AuthUser = { id: string; email: string; created_at: string | null };
export type Me = { auth_enabled: boolean; user: AuthUser | null; learner_id: string };
export type SessionResult = { user: AuthUser; merged: Record<string, number> };

// Anonymous ids this browser created (the progress client and the quiz/library client keep one each); the server
// merges them into the account at login so nothing learned before signing up is lost.
const ANON_KEYS = ["zs.learner.v1", "zs.learnerId"];
const anonymousIds = (): string[] => {
  try {
    return ANON_KEYS.map((k) => localStorage.getItem(k)).filter((v): v is string => !!v);
  } catch {
    return [];
  }
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const started = performance.now();
  const ids = anonymousIds();
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...(ids[0] ? { "X-Learner-Id": ids[0] } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    logError("auth network error", path, error);
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  log(`${method} ${path} -> ${res.status} in ${Math.round(performance.now() - started)}ms`);
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw new ApiError(data?.detail ?? `Request failed (${res.status}).`, res.status);
  return data as T;
}

/** Never throws: an unreachable or older backend just means "no accounts". */
export const getMe = (): Promise<Me | null> => call<Me>("GET", "/api/auth/me").catch(() => null);

const credentials = (email: string, password: string) => ({ email, password, learner_ids: anonymousIds() });
export const register = (email: string, password: string) => call<SessionResult>("POST", "/api/auth/register", credentials(email, password));
export const login = (email: string, password: string) => call<SessionResult>("POST", "/api/auth/login", credentials(email, password));
export const logout = () => call<{ ok: boolean }>("POST", "/api/auth/logout");
