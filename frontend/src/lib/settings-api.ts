import { request } from "./api";
import { log } from "./log";

export type Provider = "llm" | "embedding" | "image" | "ocr";
export type Source = "env" | "file" | "inherited" | "preset" | "unset";

export type FieldInfo = {
  key: string;
  env: string;
  label: string;
  hint: string;
  secret: boolean;
  choices: string[];
  source: Source;
  locked: boolean;
  saved: boolean;
  value?: string; // never present for secrets
  preset_default?: string;
  configured?: boolean; // secrets only
  last4?: string | null;
};

export type SettingsView = {
  preset: string;
  preset_source: string;
  app_mode: string;
  app_mode_source: string;
  access: "local" | "token";
  presets: { id: string; description: string; defaults: Record<string, string> }[];
  providers: Record<Provider, { label: string; fields: FieldInfo[] }>;
};

export type ProbeResult = {
  status: "ok" | "warning" | "error" | "skipped";
  latency_ms: number | null;
  detail: string;
  models?: string[];
  languages?: string[];
};
export type TestResults = Partial<Record<Provider, ProbeResult>>;

export type SettingsUpdate = { preset?: string } & Partial<Record<Provider, Record<string, string | null>>>;

const TOKEN_KEY = "zs-admin-token";
export const getToken = () => (typeof window === "undefined" ? "" : (sessionStorage.getItem(TOKEN_KEY) ?? ""));
export const setToken = (token: string) => (token ? sessionStorage.setItem(TOKEN_KEY, token) : sessionStorage.removeItem(TOKEN_KEY));

function init(method: string, body?: unknown): RequestInit {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return { method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store" };
}

export function getSettings() {
  return request<SettingsView>("/api/settings", init("GET"));
}

export function saveSettings(update: SettingsUpdate) {
  log("settings save", Object.keys(update)); // field names only, never values
  return request<SettingsView>("/api/settings", init("PUT", update));
}

export function testSettings(targets?: Provider[]) {
  return request<{ preset: string; results: TestResults }>("/api/settings/test", init("POST", targets ? { targets } : {}));
}
