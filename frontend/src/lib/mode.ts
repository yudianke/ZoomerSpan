// Backend mode: "real" talks to /api/documents..., "mock" uses lib/mock/backend.ts.
// NEXT_PUBLIC_MOCK_BACKEND = off (default, real API) | on (mock) | auto (probe). auto probes GET /api/documents once and falls back to mock.
import { API_URL } from "./api";
import { log } from "./log";

export type Mode = "real" | "mock";
const setting = (process.env.NEXT_PUBLIC_MOCK_BACKEND ?? "off").toLowerCase();

let current: Mode | null = null;
let pending: Promise<Mode> | null = null;
const listeners = new Set<() => void>();

function set(mode: Mode) {
  current = mode;
  listeners.forEach((l) => l());
}

export function getMode(): Promise<Mode> {
  if (current) return Promise.resolve(current);
  pending ??= (async () => {
    let mode: Mode;
    if (setting === "on") mode = "mock";
    else if (setting === "off") mode = "real";
    else {
      try {
        const res = await fetch(`${API_URL}/api/documents`, { method: "GET", credentials: "include" });
        mode = res.ok ? "real" : "mock";
        log(`backend probe /api/documents -> ${res.status}`);
      } catch {
        mode = "mock";
        log("backend probe failed (unreachable)");
      }
    }
    log(`document API mode: ${mode} (NEXT_PUBLIC_MOCK_BACKEND=${setting})`);
    set(mode);
    return mode;
  })();
  return pending;
}

export const subscribeMode = (l: () => void) => (listeners.add(l), () => void listeners.delete(l));
export const modeSnapshot = () => current;
