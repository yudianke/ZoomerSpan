"use client";

import { useEffect, useRef, useState } from "react";
import { useT } from "@/i18n/useI18n";

/** Title editor: Enter saves, Esc cancels, focus lands in the field with the text selected. */
export default function InlineRename({ value, onSave, onCancel, className = "" }: {
  value: string; onSave: (title: string) => Promise<void>; onCancel: () => void; className?: string;
}) {
  const t = useT();
  const [text, setText] = useState(value);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.select(); }, []);

  const submit = async () => {
    const next = text.trim();
    if (!next || next === value) return onCancel();
    setBusy(true);
    setFailed(false);
    try { await onSave(next); } catch { setFailed(true); setBusy(false); }
  };

  return (
    <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="flex flex-wrap items-center gap-2">
      <input
        ref={input} value={text} onChange={(e) => setText(e.target.value)} maxLength={200} disabled={busy} aria-label={t("library.renameLabel")}
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onCancel(); } }}
        className={`min-w-0 flex-1 rounded-lg border-2 border-brand bg-white px-2 py-1 font-bold text-ink ${className}`}
      />
      <button type="submit" disabled={busy} className="rounded-lg bg-brand px-3 py-1 text-sm font-bold text-white">{t("library.save")}</button>
      <button type="button" disabled={busy} onClick={onCancel} className="rounded-lg px-3 py-1 text-sm font-bold underline">{t("library.cancel")}</button>
      {failed && <p role="alert" className="w-full text-sm font-bold text-red-800">{t("library.actionFailed")}</p>}
    </form>
  );
}
