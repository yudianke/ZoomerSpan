"use client";

import { useState } from "react";
import type { ProgressMode } from "@/lib/api/progress";
import { BookIcon, LockIcon } from "./icons";
import "./progress.css";

const MODES: { id: ProgressMode; title: string; blurb: string; points: string[]; icon: React.ReactNode }[] = [
  { id: "free", title: "Free mode", blurb: "Read in any order, at your own pace.",
    points: ["Jump to any lesson", "Quizzes are optional", "Your XP and streak still count"], icon: <BookIcon size={22} /> },
  { id: "mandatory", title: "Challenge mode", blurb: "Unlock lessons one by one, like levels in a game.",
    points: ["Finish a lesson and pass its quiz to unlock the next", "Modules open in order", "Great for exam prep"], icon: <LockIcon size={22} /> },
];

type Props = {
  initial?: ProgressMode;
  onConfirm: (mode: ProgressMode) => void;
  confirmLabel?: string;
  busy?: boolean;
  /** Shown when switching later: reassures that nothing is lost. */
  switching?: boolean;
};

export default function ModeSelector({ initial = "free", onConfirm, confirmLabel = "Start reading", busy = false, switching = false }: Props) {
  const [mode, setMode] = useState<ProgressMode>(initial);
  return (
    <div className="zs-rise">
      <div role="radiogroup" aria-label="Learning mode" className="grid gap-4 sm:grid-cols-2">
        {MODES.map((m) => {
          const on = mode === m.id;
          return (
            <button key={m.id} type="button" role="radio" aria-checked={on} onClick={() => setMode(m.id)}
              className={`card p-5 text-left transition ${on ? "border-brand bg-sky ring-2 ring-brand" : "hover:border-brand/50"}`}>
              <span className={`mb-3 inline-flex size-10 items-center justify-center rounded-full ${on ? "bg-brand text-white" : "bg-soft text-brand"}`}>{m.icon}</span>
              <span className="block text-xl font-bold">{m.title}</span>
              <span className="mt-1 block text-muted">{m.blurb}</span>
              <ul className="mt-3 space-y-1 text-sm">
                {m.points.map((p) => <li key={p} className="flex gap-2"><span className="text-brand" aria-hidden>•</span>{p}</li>)}
              </ul>
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-sm text-muted">
        {switching ? "Switching never erases progress: finished lessons stay finished." : "You can change this any time. Finished lessons always stay finished."}
      </p>
      <button type="button" className="btn btn-primary mt-4" disabled={busy} onClick={() => onConfirm(mode)}>{confirmLabel}</button>
    </div>
  );
}
