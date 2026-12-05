"use client";

import type { ReadAloud } from "./useReadAloud";

const RATES = [0.6, 0.8, 1, 1.25, 1.5, 2];

/** Transport controls for useReadAloud(). `onPlay` starts from the first or the current panel. */
export default function ReadAloudBar({ ra, onPlay, label = "Read aloud" }: { ra: ReadAloud; onPlay: () => void; label?: string }) {
  if (!ra.supported) {
    return <p className="rounded-lg border border-line bg-soft p-3 text-sm text-muted">Read aloud is not available in this browser. A screen reader can read this text version instead.</p>;
  }
  const btn = "rounded-lg border border-brand px-3 py-1.5 font-bold text-brand hover:bg-sky disabled:opacity-40 disabled:hover:bg-transparent";
  const active = ra.state !== "idle";
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-soft p-3">
      {ra.state === "playing" ? (
        <button type="button" onClick={ra.pause} className={btn}>Pause</button>
      ) : ra.state === "paused" ? (
        <button type="button" onClick={ra.resume} className={btn}>Resume</button>
      ) : (
        <button type="button" onClick={onPlay} className={`${btn} bg-brand text-white hover:bg-brand-dark`}>Read aloud</button>
      )}
      <button type="button" onClick={ra.prev} disabled={!active || ra.index <= 0} className={btn}>Previous panel</button>
      <button type="button" onClick={ra.next} disabled={!active} className={btn}>Next panel</button>
      <button type="button" onClick={ra.stop} disabled={!active} className={btn}>Stop</button>
      <label className="ml-auto flex items-center gap-2 text-sm font-bold">
        Speed
        <select value={RATES.includes(ra.rate) ? ra.rate : 1} onChange={(e) => ra.setRate(Number(e.target.value))} className="rounded-lg border border-line bg-white px-2 py-1.5 font-normal text-ink">
          {RATES.map((r) => <option key={r} value={r}>{r}x</option>)}
        </select>
      </label>
      {ra.voices.length > 1 && (
        <label className="flex items-center gap-2 text-sm font-bold">
          Voice
          <select value={ra.voiceURI} onChange={(e) => ra.setVoiceURI(e.target.value)} className="max-w-48 rounded-lg border border-line bg-white px-2 py-1.5 font-normal text-ink">
            <option value="">Default</option>
            {ra.voices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}
          </select>
        </label>
      )}
    </div>
  );
}
