"use client";

import { useCallback, useEffect, useState } from "react";
import { getCast, portraitUrl, putCast, regenerateCast, type Cast, type CastCharacter } from "@/lib/api/cast";

type Props = { documentId: string };
type Field = "name" | "appearance" | "palette" | "personality" | "catchphrase";
const FIELDS: { key: Field; label: string; rows?: number }[] = [
  { key: "name", label: "Name" },
  { key: "appearance", label: "Appearance", rows: 3 },
  { key: "palette", label: "Colors" },
  { key: "personality", label: "Personality", rows: 2 },
  { key: "catchphrase", label: "Catchphrase" },
];

/** Pick an art style and genre, then view and edit the fixed cast used for every chapter of a document. */
export default function CastPicker({ documentId }: Props) {
  const [cast, setCast] = useState<Cast | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Partial<Record<Field, string>>>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  const run = useCallback(async (label: string, job: () => Promise<Cast>) => {
    setBusy(label);
    setError("");
    try {
      setCast(await job());
      setDrafts({});
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(null);
    }
  }, []);

  useEffect(() => {
    // Initial load; run() owns loading and error state.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void run("Loading cast", () => getCast(documentId));
  }, [documentId, run]);

  if (!cast) {
    return (
      <section aria-label="Cast" className="card p-5">
        {error ? <p role="alert" className="font-bold text-red-700">{error}</p> : <p aria-live="polite">Loading cast…</p>}
      </section>
    );
  }

  const value = (c: CastCharacter, key: Field) => drafts[c.id]?.[key] ?? c[key];
  const dirty = Object.keys(drafts).length > 0;
  const edit = (id: string, key: Field, text: string) => setDrafts((d) => ({ ...d, [id]: { ...d[id], [key]: text } }));
  const save = () =>
    run("Saving", () =>
      putCast(documentId, {
        characters: cast.characters.map((c) => ({
          id: c.id, name: value(c, "name"), appearance: value(c, "appearance"), palette: value(c, "palette"),
          personality: value(c, "personality"), catchphrase: value(c, "catchphrase"),
        })),
      }),
    );
  const needsPortraits = cast.characters.some((c) => !c.ref_url || c.ref_stale);

  return (
    <section aria-label="Cast" className="card p-5 sm:p-6" aria-busy={busy !== null}>
      <h2 className="text-2xl font-bold">Cast and art style</h2>
      <p className="mt-1 text-sm text-muted">
        The same characters and look are used in every chapter of this document.
        {!cast.live_refs && " Portraits are offline placeholders until the image model is connected."}
      </p>

      <Choice label="Art style" value={cast.style} disabled={busy !== null}
        options={cast.styles.map((s) => ({ id: s.id, label: s.label }))}
        onChange={(style) => run("Saving", () => putCast(documentId, { style: style as Cast["style"] }))} />
      <Choice label="Genre" value={cast.genre} disabled={busy !== null}
        options={cast.genres}
        onChange={(genre) => run("Saving", () => putCast(documentId, { genre }))} />

      <ul className="mt-6 grid gap-4 sm:grid-cols-2">
        {cast.characters.map((c) => (
          <li key={c.id} className="rounded-xl border border-line p-4">
            <div className="flex gap-3">
              {c.ref_url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={portraitUrl(c.ref_url)} alt={`Reference portrait of ${c.name}`}
                  className="h-28 w-28 shrink-0 rounded-lg border border-line object-cover" />
              ) : (
                <div className="flex h-28 w-28 shrink-0 items-center justify-center rounded-lg bg-soft text-center text-xs text-muted">
                  No portrait yet
                </div>
              )}
              <div className="min-w-0 flex-1 text-sm">
                <p className="truncate text-lg font-bold">{value(c, "name")}</p>
                <p className="text-muted">
                  {c.ref_mode === "placeholder" ? "Placeholder portrait" : c.ref_mode === "live" ? "Reference portrait" : "Not drawn"}
                  {c.ref_stale && " · out of date"}
                </p>
                <button type="button" disabled={busy !== null} className="mt-2 font-bold text-brand underline disabled:opacity-50"
                  onClick={() => run(`Drawing ${c.name}`, () => regenerateCast(documentId, c.id))}>
                  {c.ref_url ? "Redraw portrait" : "Draw portrait"}
                </button>
              </div>
            </div>
            <div className="mt-3 space-y-2">
              {FIELDS.map((f) => (
                <label key={f.key} className="block text-sm font-bold">
                  {f.label}
                  {f.rows ? (
                    <textarea rows={f.rows} value={value(c, f.key)} onChange={(e) => edit(c.id, f.key, e.target.value)}
                      className="mt-1 block w-full rounded-lg border border-line p-2 font-normal" />
                  ) : (
                    <input value={value(c, f.key)} onChange={(e) => edit(c.id, f.key, e.target.value)}
                      className="mt-1 block w-full rounded-lg border border-line p-2 font-normal" />
                  )}
                </label>
              ))}
            </div>
          </li>
        ))}
      </ul>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button type="button" disabled={!dirty || busy !== null} onClick={save} className="btn btn-primary disabled:opacity-50">
          Save character changes
        </button>
        <button type="button" disabled={busy !== null || !needsPortraits} onClick={() => run("Drawing portraits", () => regenerateCast(documentId))}
          className="btn btn-outline disabled:opacity-50">
          Draw missing portraits
        </button>
        <span aria-live="polite" className="text-sm text-muted">{busy ? `${busy}…` : ""}</span>
      </div>
      {error && <p role="alert" className="mt-3 font-bold text-red-700">{error}</p>}
    </section>
  );
}

function Choice({ label, options, value, onChange, disabled }: {
  label: string; options: { id: string; label: string }[]; value: string; onChange: (id: string) => void; disabled: boolean;
}) {
  return (
    <fieldset className="mt-4">
      <legend className="font-bold">{label}</legend>
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map((o) => (
          <button key={o.id} type="button" disabled={disabled} aria-pressed={value === o.id} onClick={() => onChange(o.id)}
            className={`rounded-full border px-4 py-1.5 font-bold ${value === o.id ? "border-ink bg-ink text-white" : "border-line bg-white hover:bg-soft"} disabled:opacity-60`}>
            {o.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
