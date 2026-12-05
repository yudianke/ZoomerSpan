"use client";

import { useEffect, useId, useRef, useState } from "react";
import { FONT_SCALE, useA11ySettings, type A11ySettings } from "./settings";

const FONTS: { id: A11ySettings["font"]; label: string; family?: string }[] = [
  { id: "default", label: "Standard" },
  { id: "atkinson", label: "Atkinson Hyperlegible", family: '"Atkinson Hyperlegible", system-ui, sans-serif' },
  { id: "dyslexic", label: "OpenDyslexic", family: '"OpenDyslexic", system-ui, sans-serif' },
];

function Radios<T extends string>({ legend, name, value, options, onChange }: { legend: string; name: string; value: T; options: { id: T; label: string; family?: string }[]; onChange: (v: T) => void }) {
  return (
    <fieldset className="space-y-1">
      <legend className="font-bold">{legend}</legend>
      {options.map((o) => (
        <label key={o.id} className="flex items-center gap-2" style={o.family ? { fontFamily: o.family } : undefined}>
          <input type="radio" name={name} checked={value === o.id} onChange={() => onChange(o.id)} className="size-4 accent-brand" />
          {o.label}
        </label>
      ))}
    </fieldset>
  );
}

/**
 * Reading settings button + popover: text size, line spacing, font, contrast, motion.
 * Saved in localStorage and applied to the whole app. `tone="dark"` for dark toolbars (the comic reader).
 */
export default function ReadingSettings({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { settings, update, reset } = useA11ySettings();
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ top: 0, right: 12 });
  const id = useId();
  const btn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  function toggle() {
    if (!open && btn.current) {
      const r = btn.current.getBoundingClientRect();
      setPos({ top: r.bottom + 8, right: Math.max(12, window.innerWidth - r.right) });
    }
    setOpen((o) => !o);
  }

  // Move focus into the panel on open; Escape or an outside click closes it and returns focus to the button.
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>("input")?.focus();
    const close = (refocus: boolean) => { setOpen(false); if (refocus) btn.current?.focus(); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(true); } };
    const onDown = (e: MouseEvent) => { if (!panel.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) close(false); };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey, true); document.removeEventListener("mousedown", onDown); };
  }, [open]);

  const scalePct = Math.round(settings.fontScale * 100);
  return (
    <>
      <button
        ref={btn}
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-haspopup="dialog"
        onClick={toggle}
        className={tone === "dark" ? "rounded-lg px-3 py-1.5 text-sm font-bold hover:bg-white/10" : "rounded-lg border border-line px-3 py-2 text-sm font-bold text-brand hover:bg-sky max-sm:px-2"}
      >
        <span aria-hidden>Aa</span> <span className={tone === "dark" ? "max-sm:sr-only" : "sr-only sm:not-sr-only"}>Reading</span><span className="sr-only"> settings</span>
      </button>
      {open && (
        <div
          ref={panel}
          id={id}
          role="dialog"
          aria-label="Reading settings"
          style={{ top: pos.top, right: pos.right }}
          className="fixed z-[70] max-h-[calc(100dvh-5rem)] w-80 max-w-[calc(100vw-1.5rem)] space-y-4 overflow-y-auto rounded-xl border-2 border-line bg-white p-4 text-left text-base font-normal text-ink shadow-2xl"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold">Reading settings</h2>
            <button type="button" onClick={() => { setOpen(false); btn.current?.focus(); }} className="rounded-lg border border-line px-3 py-1 text-sm font-bold">Close</button>
          </div>

          <div>
            <label htmlFor={`${id}-size`} className="flex justify-between font-bold">Text size <span>{scalePct}%</span></label>
            <input
              id={`${id}-size`}
              type="range"
              min={FONT_SCALE.min}
              max={FONT_SCALE.max}
              step={FONT_SCALE.step}
              value={settings.fontScale}
              aria-valuetext={`${scalePct} percent`}
              onChange={(e) => update({ fontScale: Number(e.target.value) })}
              className="w-full accent-brand"
            />
          </div>

          <Radios legend="Line spacing" name={`${id}-lh`} value={settings.lineHeight} onChange={(lineHeight) => update({ lineHeight })} options={[{ id: "default", label: "Standard" }, { id: "comfortable", label: "Comfortable" }, { id: "extra", label: "Extra wide" }]} />
          <Radios legend="Font" name={`${id}-font`} value={settings.font} onChange={(font) => update({ font })} options={FONTS} />
          <Radios legend="Contrast" name={`${id}-contrast`} value={settings.contrast} onChange={(contrast) => update({ contrast })} options={[{ id: "system", label: "Match my device" }, { id: "normal", label: "Standard" }, { id: "high", label: "High contrast" }]} />
          <Radios legend="Motion" name={`${id}-motion`} value={settings.motion} onChange={(motion) => update({ motion })} options={[{ id: "system", label: "Match my device" }, { id: "reduce", label: "Reduce motion" }]} />

          <button type="button" onClick={reset} className="btn btn-outline w-full py-1.5">Reset to defaults</button>
          <p className="text-xs text-muted">Saved on this device. Fonts: Atkinson Hyperlegible and OpenDyslexic, both under the SIL Open Font License 1.1.</p>
        </div>
      )}
    </>
  );
}
