import { useId } from "react";
import type { FieldInfo, Provider, Source } from "@/lib/settings-api";

const SOURCE_LABEL: Record<Source, string> = {
  env: "environment variable (locked)", file: "saved here", inherited: "same as the LLM", preset: "preset default", unset: "not set",
};

type Props = {
  provider: Provider;
  field: FieldInfo;
  presetDefault: string;
  draft: string | null | undefined; // undefined = untouched, null = reset to preset default
  models?: string[];
  onChange: (value: string | null | undefined) => void;
};

export default function FieldRow({ provider, field, presetDefault, draft, models, onChange }: Props) {
  const id = useId();
  const listId = `${id}-models`;
  const secret = field.secret;
  const bm25 = provider === "embedding" && field.key === "base_url";
  const savedValue = field.source === "file" ? (field.value ?? "") : "";
  const shown = draft === undefined ? savedValue : (draft ?? "");
  const placeholder = secret
    ? field.configured ? `Configured${field.last4 ? ` (ends ${field.last4})` : ""}: type to replace` : "Not set"
    : field.locked ? (field.value ?? "") : presetDefault || (field.source === "inherited" ? (field.value ?? "") : "");
  const effectiveEmpty = bm25 && (draft === "" || (draft === undefined && field.source === "file" && savedValue === ""));
  const modified = draft !== undefined;
  const canReset = !field.locked && (field.saved || modified) && draft !== null;

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <label htmlFor={id} className="font-bold">{field.label}</label>
        <span className="text-sm text-muted">
          {SOURCE_LABEL[field.source]}{!secret && field.value && field.source !== "env" && field.source !== "file" ? `: ${field.value}` : ""}
          {secret && field.configured && ` (${field.last4 ? `ends ${field.last4}` : "configured"})`}
        </span>
      </div>
      {field.choices.length > 0 ? (
        <select
          id={id} disabled={field.locked} value={shown} onChange={(e) => onChange(e.target.value || null)}
          className="mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 disabled:bg-soft"
        >
          <option value="">{presetDefault ? `Preset default (${presetDefault})` : "Preset default"}</option>
          {field.choices.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      ) : (
        <input
          id={id} type={secret ? "password" : "text"} autoComplete="off" spellCheck={false}
          disabled={field.locked || effectiveEmpty} value={effectiveEmpty ? "" : shown} placeholder={placeholder}
          list={models && field.key === "model" ? listId : undefined}
          onChange={(e) => onChange(e.target.value === "" && !secret ? null : e.target.value)}
          className="mt-1 w-full rounded-lg border border-line px-3 py-2 disabled:bg-soft"
        />
      )}
      {models && field.key === "model" && <datalist id={listId}>{models.map((m) => <option key={m} value={m} />)}</datalist>}
      {field.hint && <p className="mt-1 text-sm text-muted">{field.hint}</p>}
      {bm25 && !field.locked && (
        <label className="mt-2 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={effectiveEmpty} onChange={(e) => onChange(e.target.checked ? "" : null)} />
          Keyword search only (no embedding server)
        </label>
      )}
      {canReset && !effectiveEmpty && (
        <button type="button" className="mt-1 text-sm text-brand underline" onClick={() => onChange(field.saved ? null : undefined)}>
          {modified && !field.saved ? "Undo" : "Reset to preset default"}
        </button>
      )}
    </div>
  );
}
