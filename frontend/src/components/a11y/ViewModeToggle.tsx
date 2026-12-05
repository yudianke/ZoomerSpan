"use client";

import { announce, updateSettings, useA11ySettings } from "./settings";

/** Comic / Text version switch. Moves focus to the text heading when switching to text; announces either way. */
export default function ViewModeToggle({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { settings } = useA11ySettings();
  const set = (textMode: boolean) => {
    if (textMode === settings.textMode) return;
    updateSettings({ textMode });
    announce(textMode ? "Showing the text version." : "Showing the comic.");
    if (textMode) setTimeout(() => document.querySelector<HTMLElement>('[data-a11y-focus="text"]')?.focus(), 50);
  };
  const base = "px-3 py-1.5 text-sm font-bold";
  const on = tone === "dark" ? "bg-white text-ink" : "bg-brand text-white";
  const off = tone === "dark" ? "text-white hover:bg-white/10" : "text-brand hover:bg-sky";
  return (
    <div role="group" aria-label="Comic or text version" className={`inline-flex overflow-hidden rounded-lg border ${tone === "dark" ? "border-white/40" : "border-brand"}`}>
      <button type="button" aria-pressed={!settings.textMode} onClick={() => set(false)} className={`${base} ${!settings.textMode ? on : off}`}>Comic</button>
      <button type="button" aria-pressed={settings.textMode} onClick={() => set(true)} className={`${base} ${settings.textMode ? on : off}`}>Text</button>
    </div>
  );
}
