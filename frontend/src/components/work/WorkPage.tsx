"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import Cover from "@/components/Cover";
import { useDoc } from "@/components/doc/DocContext";
import StatusDot from "@/components/doc/StatusDot";
import { getSectionChapter } from "@/lib/docs-api";
import { buildModules, lessonsOf, unlockHint, type LessonState } from "@/lib/learning";
import { useLearning } from "@/lib/useLearning";
import { useT } from "@/i18n/useI18n";
import type { Key } from "@/i18n/dict";
import { log } from "@/lib/log";
import { useDocProgress, type LearnMode } from "@/lib/progress";
import type { Character, Section } from "@/lib/types";
import { CastPicker } from "@/components/cast";
import { modeSnapshot, subscribeMode } from "@/lib/mode";
import ProgressBar from "./ProgressBar";

const STATE_LABEL: Record<LessonState, Key> = { locked: "work.state.locked", available: "work.state.available", in_progress: "work.state.in_progress", completed: "work.state.completed" };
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
  const learning = useLearning(doc, id);
  const view = learning.view;
  const t = useT();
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

  const chooseMode = (m: LearnMode) => { log("learning mode", id, m); void learning.setMode(m); };

  return (
    <div className="wrap my-8">
      <section className="grid gap-6 rounded-3xl bg-sky p-6 md:grid-cols-[12rem_1fr] md:p-8">
        <Cover title={doc.title} className="w-40 md:w-full" />
        <div>
          <p className="text-sm font-bold uppercase tracking-wide text-brand">{t("work.series")}</p>
          <h1 className="text-3xl font-bold sm:text-4xl">{doc.title}</h1>
          <p className="mt-2 max-w-2xl text-muted">
            {t("work.intro", { pages: doc.page_count, modules: mods.length, lessons: lessons.length })}
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm font-bold">
            <span className="rounded-full bg-white px-3 py-1">⭐ {t("work.xp", { xp: view.xp })}{view.server && ` · ${t("work.level", { level: view.level })}`}</span>
            <span className="rounded-full bg-white px-3 py-1">🔥 {t("work.streak", { days: view.streak_days })}</span>
            {view.badges.map((b) => <span key={b.id} className="rounded-full bg-white px-3 py-1" title={b.description}>🏅 {b.title}</span>)}
          </div>
          <ProgressBar value={done} max={lessons.length} label={t("work.seriesProgress", { done, total: lessons.length })} className="mt-5 max-w-xl" />
          <p className="mt-1 text-sm">{t("work.lessonsDone", { done, total: lessons.length })}</p>
          <div className="mt-4 flex flex-wrap gap-3">
            {resume ? (
              <Link href={`/doc/${id}/section/${resume.id}`} onClick={() => log("continue", resume.id)} className="btn btn-primary">
                {done || p?.lastSectionId ? t("work.continue") : t("work.start")}: {resume.title}
              </Link>
            ) : (
              <p className="font-bold text-green-800">{t("work.allDone")} 🎉</p>
            )}
            <Link href={`/doc/${id}/read?page=${p?.lastPage ?? 1}`} className="btn btn-outline">{t("gen.readOriginal")}</Link>
          </div>
        </div>
      </section>

      {!view.modeChosen ? (
        <section aria-labelledby="mode-h" className="card mt-6 p-6">
          <h2 id="mode-h" className="text-2xl font-bold">{t("work.howLearn")}</h2>
          <p className="text-muted">{t("work.changeLater")}</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <button type="button" onClick={() => chooseMode("free")} className="rounded-2xl border border-line p-5 text-left hover:border-brand hover:bg-sky">
              <strong className="text-lg">{t("work.freeMode")}</strong>
              <span className="mt-1 block text-muted">{t("work.freeBlurb")}</span>
            </button>
            <button type="button" onClick={() => chooseMode("mandatory")} className="rounded-2xl border border-line p-5 text-left hover:border-brand hover:bg-sky">
              <strong className="text-lg">{t("work.challengeMode")}</strong>
              <span className="mt-1 block text-muted">{t("work.challengeBlurb")}</span>
            </button>
          </div>
        </section>
      ) : (
        <div className="mt-6 flex flex-wrap items-center gap-3">
          <span className="font-bold">{t("work.mode")}</span>
          <div role="group" aria-label={t("work.modeLabel")} className="flex gap-1 rounded-full border border-line p-1 text-sm">
            {(["free", "mandatory"] as const).map((m) => (
              <button key={m} type="button" aria-pressed={view.mode === m} onClick={() => chooseMode(m)} className={`rounded-full px-4 py-1 font-bold ${view.mode === m ? "bg-ink text-white" : "text-muted hover:bg-soft"}`}>
                {m === "free" ? t("work.free") : t("work.challenge")}
              </button>
            ))}
          </div>
          <span className="text-sm text-muted">{view.mode === "free" ? t("work.freeHint") : t("work.challengeHint")}</span>
        </div>
      )}

      {backend === "real" && <section aria-label={t("work.cast")} className="mt-6"><CastPicker documentId={id} /></section>}

      {backend !== "real" && cast.length > 0 && (
        <section aria-label={t("work.characters")} className="mt-6">
          <h2 className="text-xl font-bold">{t("work.characters")}</h2>
          <ul className="mt-2 flex flex-wrap gap-3">
            {cast.map((c) => (
              <li key={c.id} className="card px-4 py-2"><strong>{c.name}</strong><span className="block max-w-56 text-xs text-muted">{c.description}</span></li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label={t("work.modules")} className="mt-8 space-y-4">
        <h2 className="text-2xl font-bold">{t("work.modules")}</h2>
        {mods.map((m) => {
          const mp = view.modules.find((x) => x.id === m.id) ?? { completed: 0, total: m.lessons.length };
          const expanded = isOpen(m.id);
          return (
            <article key={m.id} className="card p-5 [content-visibility:auto]">
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" aria-expanded={expanded} aria-controls={`mod-${m.id}`} onClick={() => toggle(m.id)} className="min-w-0 flex-1 text-left">
                  <h3 className="text-xl font-bold"><span aria-hidden className="mr-2 text-muted">{expanded ? "▾" : "▸"}</span>{m.title}</h3>
                  <p className="mt-1 text-sm text-muted">{m.objectives} · {t("work.moduleMeta", { min: m.minutes, n: m.lessons.length })}</p>
                </button>
                <div className="w-44">
                  <ProgressBar value={mp.completed} max={mp.total} label={t("work.moduleProgress", { title: m.title, done: mp.completed, total: mp.total })} />
                  <p className="mt-1 text-right text-xs">{t("work.moduleDone", { done: mp.completed, total: mp.total })}</p>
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
  const t = useT();
  const locked = state === "locked";
  const body = (
    <>
      <span aria-hidden className={`flex aspect-3/4 w-12 shrink-0 items-center justify-center rounded-lg text-lg font-extrabold ${locked ? "bg-soft text-muted" : "bg-linear-to-br from-brand to-navy text-white"}`}>{locked ? "🔒" : index}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-bold">{lesson.title}</span>
        <span className="block text-sm text-muted">{locked ? hint : t("work.lessonMeta", { a: lesson.page_start, b: lesson.page_end, m: Math.max(1, Math.round(lesson.word_count / 220)) })}</span>
      </span>
      <StatusDot status={lesson.status} withLabel />
      <span className={`shrink-0 rounded-full px-3 py-0.5 text-xs font-bold ${STATE_STYLE[state]}`}>{t(STATE_LABEL[state])}{state === "in_progress" && readPct > 0 ? ` ${Math.round(readPct * 100)}%` : ""}</span>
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
