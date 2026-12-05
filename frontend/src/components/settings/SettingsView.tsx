"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import { log, logError } from "@/lib/log";
import {
  getSettings, getToken, saveSettings, setToken, testSettings,
  type Provider, type SettingsUpdate, type SettingsView as View, type TestResults,
} from "@/lib/settings-api";
import FieldRow from "./FieldRow";
import ProbeChip from "./ProbeChip";

const PRESET_TITLES: Record<string, string> = { demo: "Demo", local: "Local", cloud: "OpenAI cloud", gateway: "Gateway" };
const PROVIDERS: Provider[] = ["llm", "embedding", "image", "ocr"];

export default function SettingsView() {
  const [view, setView] = useState<View | null>(null);
  const [preset, setPreset] = useState("");
  const [draft, setDraft] = useState<Record<string, string | null>>({}); // "llm.model" -> value | null (reset)
  const [results, setResults] = useState<TestResults>({});
  const [busy, setBusy] = useState<"" | "save" | "test">("");
  const [error, setError] = useState("");
  const [denied, setDenied] = useState<401 | 403 | 0>(0);
  const [token, setTokenInput] = useState(getToken);
  const [notice, setNotice] = useState("");

  const applyView = useCallback((data: View) => {
    setView(data);
    setPreset(data.preset);
    setDraft({});
    setDenied(0);
    setError("");
  }, []);

  const fail = useCallback((e: unknown) => {
    logError("settings load failed", e);
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) setDenied(e.status);
    else setError(e instanceof Error ? e.message : "Could not load settings.");
  }, []);

  const load = useCallback(() => getSettings().then(applyView, fail), [applyView, fail]);

  useEffect(() => {
    let alive = true;
    getSettings().then((data) => alive && applyView(data), (e) => alive && fail(e));
    return () => { alive = false; };
  }, [applyView, fail]);

  const dirty = view !== null && (preset !== view.preset || Object.keys(draft).length > 0);

  function payload(): SettingsUpdate {
    const update: SettingsUpdate = {};
    if (view && preset !== view.preset) update.preset = preset;
    for (const [id, value] of Object.entries(draft)) {
      const [provider, key] = id.split(".") as [Provider, string];
      (update[provider] ??= {})[key] = value;
    }
    return update;
  }

  async function save(thenTest: boolean) {
    setBusy("save");
    setError("");
    setNotice("");
    try {
      const data = await saveSettings(payload());
      setView(data);
      setPreset(data.preset);
      setDraft({});
      setNotice("Saved. New requests use these settings.");
      if (thenTest) await runTest();
    } catch (e) {
      logError("settings save failed", e);
      setError(e instanceof Error ? e.message : "Save failed.");
    } finally {
      setBusy("");
    }
  }

  async function runTest() {
    setBusy("test");
    setError("");
    try {
      const out = await testSettings();
      setResults(out.results);
      log("settings test", Object.fromEntries(Object.entries(out.results).map(([k, v]) => [k, v.status])));
    } catch (e) {
      logError("settings test failed", e);
      setError(e instanceof Error ? e.message : "Test failed.");
    } finally {
      setBusy("");
    }
  }

  if (denied) {
    return (
      <main className="wrap max-w-2xl py-10">
        <h1 className="text-3xl font-extrabold">Settings</h1>
        <div className="card mt-6 p-6" role="alert">
          <p className="font-bold">{denied === 401 ? "This server needs an admin token." : "Settings are only available from the machine running ZoomerSpan."}</p>
          <p className="mt-2 text-muted">
            {denied === 401
              ? "Enter the value of the ADMIN_TOKEN environment variable. It stays in this browser tab only."
              : "Open this page on that machine, or start the server with ADMIN_TOKEN set and enter it here."}
          </p>
          <form
            className="mt-4 flex gap-3"
            onSubmit={(e) => { e.preventDefault(); setToken(token.trim()); void load(); }}
          >
            <input
              type="password" autoComplete="off" value={token} onChange={(e) => setTokenInput(e.target.value)}
              aria-label="Admin token" placeholder="Admin token" className="min-w-0 flex-1 rounded-lg border border-line px-3 py-2"
            />
            <button className="btn btn-primary" type="submit">Unlock</button>
          </form>
        </div>
      </main>
    );
  }
  if (!view) {
    return (
      <main className="wrap max-w-3xl py-10">
        <h1 className="text-3xl font-extrabold">Settings</h1>
        <p className="mt-6 text-muted" role={error ? "alert" : "status"}>{error || "Loading settings..."}</p>
        {error && <button className="btn btn-outline mt-4" onClick={() => void load()}>Retry</button>}
      </main>
    );
  }

  const selected = view.presets.find((p) => p.id === preset);
  return (
    <main className="wrap max-w-3xl py-10">
      <h1 className="text-3xl font-extrabold">Settings</h1>
      <p className="mt-2 text-muted">
        Choose where text, search and images come from. Run everything on your own machine, or use a hosted service.
        Values set as environment variables override this page.
      </p>

      <section aria-labelledby="preset-heading" className="mt-8">
        <h2 id="preset-heading" className="text-xl font-bold">Preset</h2>
        <div role="radiogroup" aria-labelledby="preset-heading" className="mt-3 grid gap-3 sm:grid-cols-2">
          {view.presets.map((p) => (
            <label
              key={p.id}
              className={`card cursor-pointer p-4 ${preset === p.id ? "border-brand bg-sky ring-2 ring-brand" : "hover:bg-soft"}`}
            >
              <input
                type="radio" name="preset" value={p.id} checked={preset === p.id} className="sr-only"
                onChange={() => setPreset(p.id)}
              />
              <span className="block font-bold">{PRESET_TITLES[p.id] ?? p.id}{p.id === view.preset && " (active)"}</span>
              <span className="mt-1 block text-sm text-muted">{p.description}</span>
            </label>
          ))}
        </div>
        {view.app_mode_source === "env" && (
          <p className="mt-3 rounded-lg bg-soft p-3 text-sm" role="note">
            Mode is pinned to <strong>{view.app_mode}</strong> by the APP_MODE environment variable, whatever preset you pick.
          </p>
        )}
        {view.preset_source === "env" && (
          <p className="mt-3 rounded-lg bg-soft p-3 text-sm" role="note">
            The active preset comes from the PROVIDER_PRESET environment variable; saved here, it applies once that variable is removed.
          </p>
        )}
      </section>

      {PROVIDERS.map((provider) => {
        const section = view.providers[provider];
        const probe = results[provider];
        return (
          <section key={provider} aria-labelledby={`h-${provider}`} className="card mt-6 p-5">
            <div className="flex flex-wrap items-center gap-3">
              <h2 id={`h-${provider}`} className="text-xl font-bold">{section.label}</h2>
              {probe && <ProbeChip result={probe} />}
            </div>
            <div className="mt-4 grid gap-4">
              {section.fields.map((f) => (
                <FieldRow
                  key={f.key}
                  provider={provider}
                  field={f}
                  presetDefault={selected?.defaults[f.env] ?? ""}
                  draft={draft[`${provider}.${f.key}`]}
                  models={provider === "llm" ? results.llm?.models : undefined}
                  onChange={(value) => setDraft((d) => {
                    const next = { ...d };
                    if (value === undefined) delete next[`${provider}.${f.key}`];
                    else next[`${provider}.${f.key}`] = value;
                    return next;
                  })}
                />
              ))}
            </div>
            {probe && probe.status !== "ok" && <p className="mt-3 text-sm text-muted">{probe.detail}</p>}
          </section>
        );
      })}

      <div className="sticky bottom-0 mt-8 flex flex-wrap items-center gap-3 border-t border-line bg-white py-4">
        <button className="btn btn-primary" disabled={!dirty || busy !== ""} onClick={() => void save(true)}>
          {busy === "save" ? "Saving..." : "Save and test"}
        </button>
        <button className="btn btn-outline" disabled={busy !== ""} onClick={() => void runTest()}>
          {busy === "test" ? "Testing..." : "Test connection"}
        </button>
        {dirty && <button className="btn btn-outline" disabled={busy !== ""} onClick={() => { setPreset(view.preset); setDraft({}); }}>Discard</button>}
        <p className="text-sm" role={error ? "alert" : "status"}>
          {error ? <span className="text-red-700">{error}</span> : notice || (dirty ? "Unsaved changes" : "")}
        </p>
      </div>
      <p className="mt-2 text-sm text-muted">Access: {view.access === "token" ? "admin token" : "this machine only"}. Keys are stored on the server and never shown again.</p>
    </main>
  );
}
