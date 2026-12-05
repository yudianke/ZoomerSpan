"use client";

import { useEffect, useRef } from "react";
import "./progress.css";

const COLORS = ["#0056d2", "#f5a623", "#22c55e", "#ec4899", "#8b5cf6"];

export default function LevelUp({ level, onClose }: { level: number; onClose: () => void }) {
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    button.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div role="dialog" aria-modal="true" aria-label={`Level ${level} reached`} className="zs-fade fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4" onClick={onClose}>
      <div className="zs-pop card relative w-full max-w-sm overflow-hidden p-8 text-center shadow-xl" onClick={(e) => e.stopPropagation()}>
        {COLORS.flatMap((c, i) => [0, 1, 2].map((j) => {
          const angle = ((i * 3 + j) / 15) * Math.PI * 2;
          return <span key={`${i}${j}`} className="zs-confetti" style={{ left: "50%", top: "30%", background: c, ["--dx" as string]: `${Math.cos(angle) * 120}px`, ["--dy" as string]: `${Math.sin(angle) * 90}px` }} />;
        }))}
        <p className="text-sm font-bold uppercase tracking-wide text-muted">Level up</p>
        <p className="my-2 text-7xl font-extrabold text-brand">{level}</p>
        <p className="text-lg">You reached level {level}. Nice work!</p>
        <button ref={button} type="button" className="btn btn-primary mt-5" onClick={onClose}>Keep going</button>
      </div>
    </div>
  );
}
