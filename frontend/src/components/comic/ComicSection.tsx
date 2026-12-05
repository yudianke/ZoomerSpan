"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Choice, { GENRES, LEVELS } from "@/components/Choice";
import { useContentLang, useT } from "@/i18n/useI18n";
import type { Key } from "@/i18n/dict";
import { useDoc } from "@/components/doc/DocContext";
import { ReadingSettings, TextModeChapter, ViewModeToggle, useA11ySettings, useInertChrome } from "@/components/a11y";
import Quiz from "@/components/Quiz";
import type { QuizCompletion } from "@/lib/api/quiz";
import ProgressBar from "@/components/work/ProgressBar";
import { generateSection, getSectionChapter } from "@/lib/docs-api";
import { awardModuleClear, BADGES, buildModules, deriveProgress, lessonsOf, recordQuiz, recordRead, skipQuiz, unlockHint, type Award } from "@/lib/learning";
import { useProgressView } from "@/lib/useProgressView";
import { sendSection } from "@/lib/progress-api";
import { log, logError } from "@/lib/log";
import { DEFAULT_READER, patchSection, readDocProgress, updateProgress, useDocProgress, type ReaderSettings } from "@/lib/progress";
import type { Mastery, SectionChapter } from "@/lib/types";
import ConceptChips from "@/components/knowledge/ConceptChips";
import { CitationPeek, type Citation } from "@/components/page-reader";
import { Concepts, PanelCard } from "./ChapterView";
import JobProgress from "./JobProgress";
import { rememberJob, savedJob } from "@/lib/jobs";

export default function ComicSection() {
  const { id, sid } = useParams<{ id: string; sid: string }>();
  const { doc, reload, setStatus } = useDoc();
  const section = doc.sections.find((s) => s.id === sid);
  const mods = useMemo(() => buildModules(doc), [doc]);
  const lessons = useMemo(() => lessonsOf(mods), [mods]);
  const view = useProgressView(doc, id);
  const state = view.sections[sid]?.status;

  const [chapter, setChapter] = useState<SectionChapter | null>(null);
  const [loadError, setLoadError] = useState("");
  const [genError, setGenError] = useState("");
  const t = useT();
  const [lang, setLang] = useContentLang();
  const [prefs, setPrefs] = useState({ genre: "fantasy", difficulty: "beginner" });
  const [attempt, setAttempt] = useState(0);
  const [jobId, setJobId] = useState<string | null>(() => (typeof localStorage === "undefined" ? null : savedJob(id, sid)));
  const jobDone = useCallback((c: SectionChapter | null) => {
    rememberJob(id, sid, null);
    setJobId(null);
    if (c) setChapter(c);
    reload();
  }, [id, sid, reload]);
  const jobStopped = useCallback(() => {
    rememberJob(id, sid, null);
    setJobId(null);
    setStatus(sid, "none");
    reload();
  }, [id, sid, reload, setStatus]);

  const [pending, setPending] = useState(false);
  const status = pending ? "generating" : (section?.status ?? "none");

  // Fetch the cached chapter once the section is ready.
  useEffect(() => {
    if (status !== "ready") return;
    let live = true;
    getSectionChapter(id, sid)
      .then((c) => { if (live) { setChapter(c); setLoadError(c ? "" : "The chapter is marked ready but could not be found."); } })
      .catch((e) => { logError("chapter load failed", e); if (live) setLoadError(e instanceof Error ? e.message : "Could not load this chapter."); });
    return () => { live = false; };
  }, [id, sid, status, attempt]);

  async function start() {
    setGenError("");
    setStatus(sid, "generating");
    setPending(true);
    try {
      const result = await generateSection(id, sid, { ...prefs, ...lang });
      if (result.chapter) setChapter(result.chapter);
      if (result.jobId) { rememberJob(id, sid, result.jobId); setJobId(result.jobId); }
      reload();
    } catch (e) {
      logError("generate failed", e);
      setStatus(sid, "error");
      setGenError(e instanceof Error ? e.message : t("gen.failed"));
    } finally {
      setPending(false);
    }
  }

  if (!section) {
    return <Page><p role="alert" className="font-bold text-red-800">This lesson does not exist. <Link href={`/doc/${id}`} className="underline">Back to the series</Link></p></Page>;
  }
  if (state === "locked") {
    return (
      <Page>
        <h1 className="text-3xl font-bold">🔒 {section.title}</h1>
        <p className="mt-2 text-lg">{view.hints[sid] ?? unlockHint(doc, mods, sid)}</p>
        <p className="mt-1 text-sm text-muted">You are in Challenge mode. Switch to Free mode on the series page to skip around.</p>
      </Page>
    );
  }
  if (status === "ready" && chapter) {
    return <Immersive key={chapter.chapter_id} docId={id} sid={sid} chapter={chapter} lessonIndex={lessons.findIndex((l) => l.id === sid)} />;
  }
  if (status === "ready") {
    return (
      <Page>
        <h1 className="text-3xl font-bold">{section.title}</h1>
        {loadError ? (
          <p role="alert" className="mt-4 rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">{loadError} <button type="button" onClick={() => setAttempt((a) => a + 1)} className="ml-2 underline">Retry</button></p>
        ) : (
          <div aria-busy="true" className="mt-4 h-48 animate-pulse rounded-2xl bg-soft"><span className="sr-only">Loading the comic…</span></div>
        )}
      </Page>
    );
  }
  if (status === "generating") {
    return (
      <Page>
        <h1 className="text-3xl font-bold">{section.title}</h1>
        {(jobId ?? section.job_id) && <JobProgress jobId={(jobId ?? section.job_id)!} onDone={jobDone} onStopped={jobStopped} />}
        {!(jobId ?? section.job_id) && <div role="status" className="card mt-4 p-6">
          <p className="text-xl font-bold">Drawing your comic…</p>
          <p className="mt-1 text-muted">This takes a little while. You can leave this page; the lesson shows as ready in the contents when it is done.</p>
          <div className="mt-4 h-2 overflow-hidden rounded-full bg-line"><div className="h-full w-1/3 rounded-full bg-brand motion-safe:animate-pulse" /></div>
          <div className="mt-4 flex gap-3">
            <Link href={`/doc/${id}/read?page=${section.page_start}`} className="btn btn-outline">Read the original meanwhile</Link>
            <Link href={`/doc/${id}`} className="btn btn-outline">Back to the series</Link>
          </div>
        </div>}
      </Page>
    );
  }
  return (
    <Page>
      <h1 className="text-3xl font-bold">{section.title}</h1>
      <p className="mt-1 text-muted">pages {section.page_start}–{section.page_end} · about {Math.max(1, Math.round(section.word_count / 220))} min of reading</p>
      <div className="card mt-5 p-6">
        <h2 className="text-xl font-bold">{status === "error" ? t("gen.failed") : t("gen.notComic")}</h2>
        {(genError || section.error) && <p role="alert" className="mt-2 font-bold text-red-800">{genError || section.error}</p>}
        <Choice label={t("gen.genre")} display={(v) => t(`genre.${v}` as Key)} options={GENRES} value={prefs.genre} onChange={(genre) => setPrefs((x) => ({ ...x, genre }))} />
        <Choice label={t("gen.difficulty")} display={(v) => t(`level.${v}` as Key)} options={LEVELS} value={prefs.difficulty} onChange={(difficulty) => setPrefs((x) => ({ ...x, difficulty }))} />
        <Choice label={t("gen.language")} display={(v) => t(`gen.language.${v}` as Key)} options={["auto", "zh-CN", "en"]} value={lang.output_language} onChange={(v) => setLang({ output_language: v as typeof lang.output_language })} />
        {lang.output_language !== "auto" && (
          <label className="mt-3 flex gap-2"><input type="checkbox" checked={lang.keep_terms_in_source_language} onChange={(e) => setLang({ keep_terms_in_source_language: e.target.checked })} />{t("gen.keepTerms")}</label>
        )}
        <p className="mt-1 text-sm text-muted">{t("gen.quoteNote")}</p>
        <div className="mt-5 flex flex-wrap gap-3">
          <button type="button" onClick={start} className="btn btn-primary">{status === "error" ? t("gen.retry") : t("gen.generate")}</button>
          <Link href={`/doc/${id}/read?page=${section.page_start}`} className="btn btn-outline">{t("gen.readOriginal")}</Link>
        </div>
      </div>
    </Page>
  );
}

function Page({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  return (
    <div className="wrap my-8 max-w-3xl">
      <Link href={`/doc/${id}`} className="text-sm font-bold text-brand hover:underline">← Back to the series</Link>
      <div className="mt-4">{children}</div>
    </div>
  );
}

// ---------------------------------------------------------------- immersive reader

function Immersive({ docId, sid, chapter: initial, lessonIndex }: { docId: string; sid: string; chapter: SectionChapter; lessonIndex: number }) {
  const router = useRouter();
  const { doc } = useDoc();
  const p = useDocProgress(docId);
  const mods = useMemo(() => buildModules(doc), [doc]);
  const lessons = useMemo(() => lessonsOf(mods), [mods]);
  const section = doc.sections.find((s) => s.id === sid)!;
  const settings: ReaderSettings = { ...DEFAULT_READER, ...p?.reader };
  useInertChrome();
  const textMode = useA11ySettings().settings.textMode; // zs-a11y: text version instead of the art
  const mode = p?.mode ?? "free";
  const saved = p?.sections[sid];

  const [chapter] = useState(initial);
  const total = chapter.panels.length; // pages: 0..total-1 panels, `total` = end page
  const [cur, setCur] = useState(() => Math.min(total, Math.max(0, saved?.panel ?? 0)));
  const [menu, setMenu] = useState(false);
  const [peek, setPeek] = useState<Citation | null>(null);
  const [guide, setGuide] = useState(() => !settings.guideSeen && settings.view === "paged" && settings.taps);
  const [quizDone, setQuizDone] = useState(false);
  const [mastery, setMastery] = useState<Mastery>({});
  const [error, setError] = useState("");
  const [awardInfo, setAwardInfo] = useState<Award & { cleared?: string; minutes?: number }>({ xp: 0, badges: [] });
  const started = useRef(0);
  const scrolled = useRef(false);
  const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const remember = useCallback((n: number) => {
    setCur(n);
    patchSection(docId, sid, { panel: n, readPct: Math.max(readDocProgress(docId)?.sections[sid]?.readPct ?? 0, n >= total ? 1 : Math.min(0.99, n / total)) });
  }, [docId, sid, total]);

  const goto = useCallback((n: number) => {
    const next = Math.min(total, Math.max(0, n));
    remember(next);
    if (settings.view === "scroll") document.getElementById(next >= total ? "end" : `panel-${next}`)?.scrollIntoView({ behavior: reduce ? "instant" : "smooth", block: "center" });
  }, [remember, total, settings.view, reduce]);

  const setReader = (patch: Partial<ReaderSettings>) => updateProgress(docId, (x) => { x.reader = { ...x.reader, ...patch }; });

  useEffect(() => {
    started.current = Date.now();
    log("open comic", docId, sid, "resume at", cur);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once per lesson
  }, []);

  // Restore the exact panel in scroll mode.
  useEffect(() => {
    if (settings.view === "scroll" && !scrolled.current) {
      scrolled.current = true;
      if (cur > 0) document.getElementById(cur >= total ? "end" : `panel-${cur}`)?.scrollIntoView({ block: "center" });
    }
  }, [settings.view, cur, total]);

  // Track the panel in view while scrolling.
  useEffect(() => {
    if (settings.view !== "scroll") return;
    const els = [...document.querySelectorAll<HTMLElement>("[data-page]")];
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) remember(Number((e.target as HTMLElement).dataset.page));
    }, { threshold: 0.6 });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [settings.view, remember, chapter]);

  // Reaching the end page completes the reading half of the lesson.
  useEffect(() => {
    if (cur >= total && (saved?.readPct ?? 0) < 1) {
      void sendSection(docId, sid, { read_pct: 100, time_spent_sec: Math.round((Date.now() - started.current) / 1000) });
      const a = recordRead(docId, sid, false, (saved?.spentMs ?? 0) + Date.now() - started.current);
      setAwardInfo((x) => ({ ...x, xp: x.xp + a.xp, badges: [...x.badges, ...a.badges] }));
    }
  }, [cur, total, docId, sid, saved?.readPct, saved?.spentMs]);

  // Keyboard: arrows turn pages in paged mode, scroll mode keeps native scrolling.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select, button[role=radio]") || e.metaKey || e.ctrlKey) return;
      if (settings.view !== "paged") return;
      if (e.key === "ArrowRight") goto(cur + 1);
      else if (e.key === "ArrowLeft") goto(cur - 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cur, goto, settings.view]);

  // Lock page scroll behind the overlay.
  useEffect(() => {
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = ""; };
  }, []);

  const prev = lessons[lessonIndex - 1];
  const next = lessons[lessonIndex + 1];
  const view = useProgressView(doc, docId);
  const nextLocked = next ? view.sections[next.id]?.status === "locked" : false;
  const passed = !!saved?.quiz?.correct;

  // Section quiz finished one attempt: report to the progress API, award XP, and unlock on pass.
  async function onQuizComplete(r: QuizCompletion) {
    setError("");
    log("quiz complete", sid, r.score, r.passed, "attempt", r.attempts);
    setQuizDone(true);
    setMastery(Object.fromEntries(r.concepts.map((c) => [c.id, c.correct ? 1 : 0] as const)));
    try {
      const names = r.concepts.filter((c) => c.correct).map((c) => c.name);
      const server = await sendSection(docId, sid, { quiz_score: r.score, quiz_passed: r.passed, has_quiz: true, concepts: names.length || !r.passed ? names : chapter.concepts.map((c) => c.name) });
      const a = recordQuiz(docId, sid, r.passed, passed);
      if (server?.xp_gained !== undefined) a.xp = server.xp_gained;
      let cleared: string | undefined = server?.module_result ? mods.find((m) => m.lessons.some((l) => l.id === sid))?.title : undefined;
      if (r.passed && !server) {
        const mod = mods.find((m) => m.lessons.some((l) => l.id === sid));
        const after = deriveProgress(doc, readDocProgress(docId), 0);
        if (mod && mod.lessons.every((l) => after.sections[l.id].status === "completed") && !(readDocProgress(docId)?.badges ?? []).includes(`module-clear:${mod.id}`)) {
          const b = awardModuleClear(docId, mod.id);
          a.xp += b.xp;
          a.badges.push(...b.badges);
          cleared = mod.title;
        }
      }
      setAwardInfo((x) => ({ xp: x.xp + a.xp, badges: [...x.badges, ...a.badges], cleared: cleared ?? x.cleared, minutes: Math.max(1, Math.round(((saved?.spentMs ?? 0) + Date.now() - started.current) / 60000)) }));
    } catch (e) {
      logError("quiz progress failed", e);
      setError(e instanceof Error ? e.message : "Could not save your quiz result.");
    }
  }

  function skipQuizNow() {
    skipQuiz(docId, sid);
    router.push(next ? `/doc/${docId}/section/${next.id}` : `/doc/${docId}`);
  }

  // "Back to the comic panel" from a wrong answer: jump to the panel by its id.
  function openPanel(panelId: string) {
    const i = chapter.panels.findIndex((p) => p.id === panelId);
    if (i >= 0) goto(i);
  }

  const tap = (dir: 1 | -1) => (settings.invert ? -dir : dir);
  const pct = Math.round((Math.min(cur, total) / total) * 100);
  const endPage = (
    <section id="end" data-page={total} aria-label="End of lesson" className="mx-auto max-w-2xl space-y-5 py-6">
      <div className="card p-6 text-center text-ink">
        <p className="text-sm font-bold uppercase text-brand">End of lesson</p>
        <h2 className="text-3xl font-bold">{section.title}</h2>
      </div>
      <Concepts chapter={chapter} mastery={mastery} docId={docId} />
      <div className="rounded-xl bg-white p-3 text-ink empty:hidden"><ConceptChips documentId={docId} sectionId={sid} /></div>
      <div className="text-ink">
        <Quiz
          key={chapter.chapter_id}
          chapterId={chapter.chapter_id}
          mode={mode === "mandatory" ? "gated" : "free"}
          onComplete={onQuizComplete}
          onSkip={skipQuizNow}
          onOpenPanel={openPanel}
          onOpenPage={(page) => setPeek({ page, label: `p.${page}` })}
        />
      </div>
      {error && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 font-bold text-red-800">{error}</p>}
      {(quizDone || passed) && (
        <div role="status" className="card border-2 border-brand p-6 text-ink">
          <h3 className="text-2xl font-bold">{awardInfo.cleared ? `🎉 Module cleared: ${awardInfo.cleared}` : passed ? "Lesson completed" : "Keep going"}</h3>
          <ul className="mt-2 space-y-1">
            <li>⭐ +{awardInfo.xp} XP this visit ({view.xp} total)</li>
            <li>🧠 Concepts mastered: {chapter.concepts.filter((c) => (mastery[c.id] ?? (passed ? 1 : 0)) === 1).map((c) => c.name).join(", ") || "none yet"}</li>
            <li>⏱ Time on this lesson: {awardInfo.minutes ?? Math.max(1, Math.round((saved?.spentMs ?? 0) / 60000))} min</li>
            {awardInfo.badges.map((b) => <li key={b} className="font-bold">🏅 Badge: {BADGES[b.split(":")[0]] ?? b}</li>)}
          </ul>
          {passed && next && (
            <p className="mt-3 font-bold text-green-800 motion-safe:animate-bounce">{mode === "mandatory" ? "🔓 Next lesson unlocked" : "Next lesson ready"}: {next.title}</p>
          )}
          <div className="mt-4 flex flex-wrap gap-3">
            {next && !nextLocked && <Link href={`/doc/${docId}/section/${next.id}`} className="btn btn-primary">Next lesson: {next.title}</Link>}
            <Link href={`/doc/${docId}`} className="btn btn-outline">Back to the series</Link>
          </div>
        </div>
      )}
    </section>
  );

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-ink text-white">
      <div className="flex items-center gap-2 border-b border-white/15 px-3 py-2">
        <Link href={`/doc/${docId}`} className="rounded-lg px-3 py-1.5 font-bold hover:bg-white/10" aria-label="Back to the series">←</Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate font-bold">{chapter.title}</h1>
          <p className="truncate text-xs text-white/70">Lesson {lessonIndex + 1} of {lessons.length} · {section.title}</p>
        </div>
        <Link href={`/doc/${docId}/section/${prev?.id ?? sid}`} aria-disabled={!prev} className={`rounded-lg px-3 py-1.5 text-sm font-bold ${prev ? "hover:bg-white/10" : "pointer-events-none opacity-30"}`}>‹ Prev</Link>
        <Link href={nextLocked || !next ? `/doc/${docId}/section/${sid}` : `/doc/${docId}/section/${next.id}`} aria-disabled={!next || nextLocked} title={nextLocked ? "Pass this quiz to unlock" : undefined} className={`rounded-lg px-3 py-1.5 text-sm font-bold ${next && !nextLocked ? "hover:bg-white/10" : "pointer-events-none opacity-30"}`}>Next ›</Link>
        <Link href={`/doc/${docId}/read?page=${chapter.source_pages?.[0] ?? section.page_start}`} className="hidden rounded-lg px-3 py-1.5 text-sm font-bold hover:bg-white/10 sm:block">Original p.{chapter.source_pages?.[0] ?? section.page_start}</Link>
        <ViewModeToggle tone="dark" />
        <ReadingSettings tone="dark" />
        <button type="button" aria-expanded={menu} onClick={() => setMenu((m) => !m)} className="rounded-lg px-3 py-1.5 text-sm font-bold hover:bg-white/10">Settings</button>
      </div>
      <div className="px-3 py-1.5">
        <ProgressBar value={cur} max={total} label={`Reading progress: ${pct}%`} />
      </div>
      {menu && (
        <div role="dialog" aria-label="Reader settings" className="absolute right-3 top-14 z-10 w-72 space-y-3 rounded-xl bg-white p-4 text-ink shadow-2xl">
          <fieldset>
            <legend className="font-bold">Reading mode (this series)</legend>
            {(["scroll", "paged"] as const).map((v) => (
              <label key={v} className="mt-1 flex gap-2"><input type="radio" name="view" checked={settings.view === v} onChange={() => { setReader({ view: v }); scrolled.current = false; }} />{v === "scroll" ? "Vertical scroll" : "Paged (one panel at a time)"}</label>
            ))}
          </fieldset>
          <label className="flex gap-2"><input type="checkbox" checked={settings.taps} onChange={(e) => setReader({ taps: e.target.checked })} />Tap zones (paged mode)</label>
          <label className="flex gap-2"><input type="checkbox" checked={settings.invert} disabled={!settings.taps} onChange={(e) => setReader({ invert: e.target.checked })} />Reverse tap zones</label>
          <button type="button" onClick={() => { setReader({ guideSeen: false }); setGuide(true); setMenu(false); }} className="text-sm font-bold text-brand underline">Show the tap guide</button>
          <button type="button" onClick={() => setMenu(false)} className="btn btn-outline block w-full py-1.5">Done</button>
        </div>
      )}

      <div id="reader-scroll" className="relative min-h-0 flex-1 overflow-y-auto px-3 py-4">
        {textMode ? (
          <div className="space-y-6">
            <TextModeChapter chapter={chapter} docId={docId} />
            {endPage}
          </div>
        ) : settings.view === "scroll" ? (
          <div className="space-y-6">
            {chapter.panels.map((panel, i) => (
              <div key={panel.id} data-page={i}><PanelCard panel={panel} index={i} chapter={chapter} docId={docId} eager={i < 2} onSource={(c) => setPeek({ ...c })} /></div>
            ))}
            {endPage}
          </div>
        ) : cur < total ? (
          <div className="flex min-h-full items-center">
            <div className="w-full" aria-live="polite"><PanelCard key={chapter.panels[cur].id} panel={chapter.panels[cur]} index={cur} chapter={chapter} docId={docId} eager onSource={(c) => setPeek({ ...c })} /></div>
          </div>
        ) : (
          endPage
        )}
        {!textMode && settings.view === "paged" && settings.taps && cur < total && (
          <>
            <button type="button" tabIndex={-1} aria-hidden onClick={() => goto(cur + tap(-1))} className="absolute inset-y-0 left-0 w-[22%]" />
            <button type="button" tabIndex={-1} aria-hidden onClick={() => goto(cur + tap(1))} className="absolute inset-y-0 right-0 w-[22%]" />
          </>
        )}
      </div>

      {!textMode && settings.view === "paged" && (
        <footer className="flex items-center justify-between border-t border-white/15 px-3 py-2 text-sm">
          <button type="button" onClick={() => goto(cur - 1)} disabled={cur <= 0} className="rounded-lg px-4 py-1.5 font-bold hover:bg-white/10 disabled:opacity-30">← Previous</button>
          <span aria-live="polite">{cur < total ? `Panel ${cur + 1} of ${total}` : "End of lesson"}</span>
          <button type="button" onClick={() => goto(cur + 1)} disabled={cur >= total} className="rounded-lg px-4 py-1.5 font-bold hover:bg-white/10 disabled:opacity-30">Next →</button>
        </footer>
      )}

      {peek && <CitationPeek documentId={docId} citation={peek} onClose={() => setPeek(null)} onOpenFull={(c) => router.push(`/doc/${docId}/read?page=${c.page}${c.quote ? `&highlight=${encodeURIComponent(c.quote.slice(0, 200))}` : ""}`)} />}

      {guide && (
        <div role="dialog" aria-label="How to turn pages" onClick={() => { setGuide(false); setReader({ guideSeen: true }); }} className="absolute inset-0 z-20 grid grid-cols-[1fr_2fr_1fr] bg-black/70 text-center text-lg font-bold">
          <div className="flex items-center justify-center bg-brand/40">{settings.invert ? "Next" : "Previous"}</div>
          <div className="flex items-center justify-center">Tap anywhere to start<br />(arrow keys work too)</div>
          <div className="flex items-center justify-center bg-brand/40">{settings.invert ? "Previous" : "Next"}</div>
        </div>
      )}
    </div>
  );
}
