"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import Cover from "@/components/Cover";
import { useDoc } from "@/components/doc/DocContext";
import StatusDot from "@/components/doc/StatusDot";
import { getSectionChapter } from "@/lib/docs-api";
import { BADGES, buildModules, lessonsOf, setMode, unlockHint, type LessonState } from "@/lib/learning";
import { useProgressView } from "@/lib/useProgressView";
import { log } from "@/lib/log";
import { useDocProgress, type LearnMode } from "@/lib/progress";
import type { Character, Section } from "@/lib/types";
import { CastPicker } from "@/components/cast";
import { modeSnapshot, subscribeMode } from "@/lib/mode";
import ProgressBar from "./ProgressBar";

const STATE_LABEL: Record<LessonState, string> = { locked: "Locked", available: "Unread", in_progress: "In progress", completed: "Completed" };
const STATE_STYLE: Record<LessonState, string> = {
  locked: "bg-soft text-muted",
  available: "bg-sky text-brand",
  in_progress: "bg-amber-100 text-amber-900",
  completed: "bg-green-100 text-green-900",
};

export default function WorkPage() {
  const { id } = useParams<{ id: string }>();
  const { doc } = useDoc();
  const p = useDocProgress(id);
  const mods = useMemo(() => buildModules(doc), [doc]);
  const lessons = useMemo(() => lessonsOf(mods), [mods]);
  const view = useProgressView(doc, id);
  const backend = useSyncExternalStore(subscribeMode, modeSnapshot, () => null);
  const [cast, setCast] = useState<Character[]>([]);
  const [open, setOpen] = useState<Set<string>>(new Set());

  const done = lessons.filter((l) => view.sections[l.id]?.status === "completed").length;
  const resume =
    lessons.find((l) => l.id === (view.currentSectionId ?? p?.lastSectionId) && ["in_progress", "available"].includes(view.sections[l.id]?.status)) ??
    lessons.find((l) => ["in_progress", "available"].includes(view.sections[l.id]?.status));
  const resumeModule = mods.find((m) => resume && m.lessons.includes(resume));

  // The cast of a series comes from its first generated chapter.
  const firstReady = doc.sections.find((s) => s.status === "ready")?.id;
  useEffect(() => {
    if (!firstReady) return;
    let live = true;
    getSectionChapter(id, firstReady).then((c) => live && c && setCast(c.characters)).catch(() => {});
    return () => { live = false; };
  }, [id, firstReady]);

  const isOpen = (mid: string) => open.has(mid) || (open.size === 0 && mid === (resumeModule ?? mods[0])?.id);
  const toggle = (mid: string) => setOpen((prev) => {
    const next = new Set(prev.size === 0 ? [(resumeModule ?? mods[0])?.id] : prev);
    if (!next.delete(mid)) next.add(mid);
    return next;
  });

  const chooseMode = (m: LearnMode) => setMode(id, m);

  return (
    <div className="wrap my-8">
      <section className="grid gap-6 rounded-3xl bg-sky p-6 md:grid-cols-[12rem_1fr] md:p-8">
        <Cover title={doc.title} className="w-40 md:w-full" />
        <div>
          <p className="text-sm font-bold uppercase tracking-wide text-brand">Series</p>
          <h1 className="text-3xl font-bold sm:text-4xl">{doc.title}</h1>
          <p className="mt-2 max-w-2xl text-muted">
            {doc.page_count} pages in {mods.length} modules and {lessons.length} lessons. Read the original any time, or turn a lesson into a comic and finish it with a short quiz.
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm font-bold">
            <span className="rounded-full bg-white px-3 py-1">⭐ {view.xp} XP</span>
            <span className="rounded-full bg-white px-3 py-1">🔥 {view.streak_days}-day streak</span>
            {(p?.badges ?? []).map((b) => <span key={b} className="rounded-full bg-white px-3 py-1" title="Badge">🏅 {BADGES[b] ?? b}</span>)}
          </div>
          <ProgressBar value={done} max={lessons.length} label={`Whole series: ${done} of ${lessons.length} lessons completed`} className="mt-5 max-w-xl" />
          <p className="mt-1 text-sm">{done} of {lessons.length} lessons completed</p>
          <div className="mt-4 flex flex-wrap gap-3">
            {resume ? (
              <Link href={`/doc/${id}/section/${resume.id}`} onClick={() => log("continue", resume.id)} className="btn btn-primary">
                {done || p?.lastSectionId ? "Continue learning" : "Start learning"}: {resume.title}
              </Link>
            ) : (
              <p className="font-bold text-green-800">All lessons completed 🎉</p>
            )}
            <Link href={`/doc/${id}/read?page=${p?.lastPage ?? 1}`} className="btn btn-outline">Read the original</Link>
          </div>
        </div>
      </section>

      {!view.modeChosen ? (
        <section aria-labelledby="mode-h" className="card mt-6 p-6">
          <h2 id="mode-h" className="text-2xl font-bold">How do you want to learn?</h2>
          <p className="text-muted">You can change this later.</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <button type="button" onClick={() => chooseMode("free")} className="rounded-2xl border border-line p-5 text-left hover:border-brand hover:bg-sky">
              <strong className="text-lg">Free mode</strong>
              <span className="mt-1 block text-muted">Jump anywhere. Quizzes are optional.</span>
            </button>
            <button type="button" onClick={() => chooseMode("mandatory")} className="rounded-2xl border border-line p-5 text-left hover:border-brand hover:bg-sky">
              <strong className="text-lg">Challenge mode</strong>
              <span className="mt-1 block text-muted">Read each lesson and pass its quiz to unlock the next.</span>
            </button>
          </div>
        </section>
      ) : (
        <div className="mt-6 flex flex-wrap items-center gap-3">
          <span className="font-bold">Mode</span>
          <div role="group" aria-label="Learning mode" className="flex gap-1 rounded-full border border-line p-1 text-sm">
            {(["free", "mandatory"] as const).map((m) => (
              <button key={m} type="button" aria-pressed={view.mode === m} onClick={() => chooseMode(m)} className={`rounded-full px-4 py-1 font-bold ${view.mode === m ? "bg-ink text-white" : "text-muted hover:bg-soft"}`}>
                {m === "free" ? "Free" : "Challenge"}
              </button>
            ))}
          </div>
          <span className="text-sm text-muted">{view.mode === "free" ? "Skip around; quizzes are optional." : "Pass each quiz to unlock the next lesson."}</span>
        </div>
      )}

      {backend === "real" && <section aria-label="Cast and art style" className="mt-6"><CastPicker documentId={id} /></section>}

      {backend !== "real" && cast.length > 0 && (
        <section aria-label="Characters" className="mt-6">
          <h2 className="text-xl font-bold">Characters</h2>
          <ul className="mt-2 flex flex-wrap gap-3">
            {cast.map((c) => (
              <li key={c.id} className="card px-4 py-2"><strong>{c.name}</strong><span className="block max-w-56 text-xs text-muted">{c.description}</span></li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="Modules" className="mt-8 space-y-4">
        <h2 className="text-2xl font-bold">Modules</h2>
        {mods.map((m) => {
          const mp = view.modules.find((x) => x.id === m.id) ?? { completed: 0, total: m.lessons.length };
          const expanded = isOpen(m.id);
          return (
            <article key={m.id} className="card p-5 [content-visibility:auto]">
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" aria-expanded={expanded} aria-controls={`mod-${m.id}`} onClick={() => toggle(m.id)} className="min-w-0 flex-1 text-left">
                  <h3 className="text-xl font-bold"><span aria-hidden className="mr-2 text-muted">{expanded ? "▾" : "▸"}</span>{m.title}</h3>
                  <p className="mt-1 text-sm text-muted">{m.objectives} · about {m.minutes} min · {m.lessons.length} lessons</p>
                </button>
                <div className="w-44">
                  <ProgressBar value={mp.completed} max={mp.total} label={`${m.title}: ${mp.completed} of ${mp.total} lessons completed`} />
                  <p className="mt-1 text-right text-xs">{mp.completed}/{mp.total} completed</p>
                </div>
              </div>
              {expanded && (
                <ol id={`mod-${m.id}`} className="mt-4 divide-y divide-line border-t border-line">
                  {m.lessons.map((l) => (
                    <Lesson key={l.id} docId={id} lesson={l} index={lessons.indexOf(l) + 1} state={view.sections[l.id]?.status ?? "available"} readPct={view.sections[l.id]?.read_pct ?? 0} hint={view.sections[l.id]?.status === "locked" ? view.hints[l.id] ?? unlockHint(doc, mods, l.id) : ""} />
                  ))}
                </ol>
              )}
            </article>
          );
        })}
      </section>
    </div>
  );
}

function Lesson({ docId, lesson, index, state, readPct, hint }: { docId: string; lesson: Section; index: number; state: LessonState; readPct: number; hint: string }) {
  const locked = state === "locked";
  const body = (
    <>
      <span aria-hidden className={`flex aspect-3/4 w-12 shrink-0 items-center justify-center rounded-lg text-lg font-extrabold ${locked ? "bg-soft text-muted" : "bg-linear-to-br from-brand to-navy text-white"}`}>{locked ? "🔒" : index}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-bold">{lesson.title}</span>
        <span className="block text-sm text-muted">{locked ? hint : `pp. ${lesson.page_start}–${lesson.page_end} · ${Math.max(1, Math.round(lesson.word_count / 220))} min read`}</span>
      </span>
      <StatusDot status={lesson.status} withLabel />
      <span className={`shrink-0 rounded-full px-3 py-0.5 text-xs font-bold ${STATE_STYLE[state]}`}>{STATE_LABEL[state]}{state === "in_progress" && readPct > 0 ? ` ${Math.round(readPct * 100)}%` : ""}</span>
    </>
  );
  return (
    <li>
      {locked ? (
        <div aria-disabled="true" className="flex items-center gap-3 py-3 opacity-70">{body}</div>
      ) : (
        <Link href={`/doc/${docId}/section/${lesson.id}`} className="flex items-center gap-3 py-3 hover:bg-sky">{body}</Link>
      )}
    </li>
  );
}
