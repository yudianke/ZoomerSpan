"use client";

import { useEffect, useRef, useState } from "react";
import { useT } from "@/i18n/useI18n";

/** "⋯" menu on a shelf card. Keyboard: Enter/Space/ArrowDown opens, arrows move, Esc closes and returns focus. */
export default function CardMenu({ title, onRename, onRemove }: { title: string; onRename: () => void; onRemove: () => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const items = () => [...(root.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); button.current?.focus(); return; }
    if (e.key === "Tab") { setOpen(false); return; }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const list = items();
    const at = list.indexOf(document.activeElement as HTMLElement);
    list[(at + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length]?.focus();
  };
  const pick = (fn: () => void) => () => { setOpen(false); fn(); };

  return (
    <div ref={root} className="absolute right-2 top-2 z-10" onKeyDown={onKey}>
      <button
        ref={button} type="button" aria-haspopup="menu" aria-expanded={open} aria-label={t("library.menu", { title })}
        onClick={() => setOpen((o) => !o)}
        className="flex h-8 w-8 items-center justify-center rounded-full bg-white/90 text-xl font-bold leading-none text-ink shadow transition hover:bg-white focus-visible:opacity-100 sm:opacity-0 sm:group-focus-within/card:opacity-100 sm:group-hover/card:opacity-100 aria-expanded:opacity-100"
      >
        <span aria-hidden="true">⋯</span>
      </button>
      {open && (
        <ul role="menu" aria-label={t("library.menu", { title })} className="absolute right-0 mt-1 w-48 overflow-hidden rounded-xl border border-black/10 bg-white py-1 text-sm font-bold shadow-xl">
          <li role="none"><button role="menuitem" type="button" onClick={pick(onRename)} className="block w-full px-3 py-2 text-left hover:bg-soft focus:bg-soft focus:outline-none">{t("library.rename")}</button></li>
          <li role="none"><button role="menuitem" type="button" onClick={pick(onRemove)} className="block w-full px-3 py-2 text-left text-red-800 hover:bg-soft focus:bg-soft focus:outline-none">{t("library.remove")}</button></li>
        </ul>
      )}
    </div>
  );
}
