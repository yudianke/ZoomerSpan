"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useDoc } from "@/components/doc/DocContext";
import ConceptChips from "@/components/knowledge/ConceptChips";
import { ReadingSettings, TextModeChapter, ViewModeToggle, useA11ySettings, useFocusTrap, useInertChrome, useReducedMotion } from "@/components/a11y";
import { CitationPeek, type Citation } from "@/components/page-reader";
import { ModuleResult, RewardLayer } from "@/components/progress";
import Quiz from "@/components/Quiz";
import ProgressBar from "@/components/work/ProgressBar";
import { useT } from "@/i18n/useI18n";
import InlineCheck from "@/components/quiz/InlineCheck";
import { inlineQuestions, type QuizCompletion, type QuizItem } from "@/lib/api/quiz";
import { buildModules, lessonsOf, skipQuiz } from "@/lib/learning";
import { stripsOf } from "@/lib/strips";
import { log, logError } from "@/lib/log";
import { DEFAULT_READER, patchSection, updateProgress, useDocProgress, type ReaderSettings } from "@/lib/progress";
import type { Learning } from "@/lib/useLearning";
import type { Mastery, SectionChapter } from "@/lib/types";
import { Concepts } from "./ChapterView";
import ComicStrip from "./ComicStrip";

const GUIDE_KEY = "zs.reader.guideSeen";
const READ_REPORT_STEP = 20; // report reading progress every 20 percentage points...
const READ_REPORT_GAP_MS = 4000; // ...but never more often than this

/** Immersive comic reader for one generated lesson, ending in the section quiz. Progress goes to the backend via `learning`. */
export default function ComicReader({ docId, sid, chapter, lessonIndex, learning }: { docId: string; sid: string; chapter: SectionChapter; lessonIndex: number; learning: Learning }) {
  const router = useRouter();
  const t = useT();
  const { doc } = useDoc();
  const { view, report, lastResult, clearResult, moduleResult, clearModuleResult } = learning;
  const p = useDocProgress(docId);
  const mods = useMemo(() => buildModules(doc), [doc]);
  const lessons = useMemo(() => lessonsOf(mods), [mods]);
  const titles = useMemo(() => Object.fromEntries(lessons.map((l) => [l.id, l.title])), [lessons]);
  const section = doc.sections.find((s) => s.id === sid)!;
  const settings: ReaderSettings = { ...DEFAULT_READER, ...p?.reader };
  useInertChrome();
  const textMode = useA11ySettings().settings.textMode; // text version instead of the art
  const saved = p?.sections[sid];

  const strips = useMemo(() => stripsOf(chapter), [chapter]);
  const total = strips.length; // pages: 0..total-1 are 4-koma strips, `total` = end page
  const [cur, setCur] = useState(() => Math.min(total, Math.max(0, saved?.panel ?? 0)));
  const [menu, setMenu] = useState(false);
  const [peek, setPeek] = useState<Citation | null>(null);
  // The tap guide shows once ever (any series): it is marked as seen the moment it appears.
  const [guide, setGuide] = useState(() => typeof localStorage !== "undefined" && !settings.guideSeen && localStorage.getItem(GUIDE_KEY) !== "1" && settings.view === "paged" && settings.taps);
  const [mastery, setMastery] = useState<Mastery>({});
  const [error, setError] = useState("");
  const started = useRef(0);
  const scrolled = useRef(false);
  const sent = useRef({ pct: 0, at: 0, end: false });
  const reduce = useReducedMotion();

  useEffect(() => { if (guide) localStorage.setItem(GUIDE_KEY, "1"); }, [guide]);

  const remember = useCallback((n: number) => {
    setCur(n);
    patchSection(docId, sid, { panel: n });
  }, [docId, sid]);

  const goto = useCallback((n: number) => {
    const next = Math.min(total, Math.max(0, n));
    remember(next);
    if (settings.view === "scroll") document.getElementById(next >= total ? "end" : `strip-${next}`)?.scrollIntoView({ behavior: reduce ? "instant" : "smooth", block: "center" });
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
      if (cur > 0) document.getElementById(cur >= total ? "end" : `strip-${cur}`)?.scrollIntoView({ block: "center" });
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

  // Reading progress -> backend (0-100): throttled while reading, immediate when the end page is reached.
  useEffect(() => {
    const spent = Math.round((Date.now() - started.current) / 1000);
    if (cur >= total) {
      if (sent.current.end) return;
      sent.current.end = true;
      void report(sid, { read_pct: 100, time_spent_sec: spent });
      return;
    }
    const pct = Math.round((cur / total) * 100);
    const now = Date.now();
    if (pct - sent.current.pct >= READ_REPORT_STEP && now - sent.current.at >= READ_REPORT_GAP_MS) {
      sent.current.pct = pct;
      sent.current.at = now;
      void report(sid, { read_pct: pct });
    }
  }, [cur, total, sid, report]);

  // Paged mode: after turning the page, focus moves to the new strip's heading (or the end-of-lesson heading) for screen readers and keyboards.
  const firstPage = useRef(true);
  useEffect(() => {
    if (firstPage.current) { firstPage.current = false; return; }
    if (settings.view !== "paged" || textMode) return;
    const h = document.querySelector<HTMLElement>(cur >= total ? "#end h2" : `#strip-${cur} h2`);
    h?.focus({ preventScroll: true });
  }, [cur, total, settings.view, textMode]);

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

  // Earlier generated lessons feed the spaced-review questions of this quiz.
  const reviewIds = useMemo(() => {
    const idx = doc.sections.findIndex((x) => x.id === sid);
    return doc.sections.slice(0, Math.max(0, idx)).filter((x) => x.status === "ready" && x.chapter_id && x.chapter_id !== chapter.chapter_id).slice(-3).map((x) => x.chapter_id!);
  }, [doc.sections, sid, chapter.chapter_id]);

  // Practice checks between panels: ungraded retrieval questions, placed after the last panel that teaches their concept.
  const [practice, setPractice] = useState<Record<number, QuizItem>>({});
  useEffect(() => {
    if (!total) return;
    let live = true;
    const want = Math.min(3, total);
    inlineQuestions(chapter.chapter_id, undefined, want)
      .then(({ items }) => {
        if (!live) return;
        const slots: Record<number, QuizItem> = {};
        items.slice(0, want).forEach((item, n) => {
          let at = -1;
          strips.forEach((st, i) => { if (st.conceptIds.includes(item.concept_id)) at = i; });
          if (at < 0) at = Math.min(total - 1, Math.round(((n + 1) * total) / (items.length + 1)) - 1);
          at = Math.max(0, at);
          while (slots[at] && at < total - 1) at++;
          if (!slots[at]) slots[at] = item;
        });
        log("practice checks placed", chapter.chapter_id, Object.keys(slots).join(","));
        setPractice(slots);
      })
      .catch((e) => logError("practice questions failed", e));
    return () => { live = false; };
  }, [chapter.chapter_id, strips, total]);

  function onPractice(item: QuizItem, graded: { correct: boolean } | null) {
    if (!graded) return;
    void report(sid, { quiz_kind: "practice", quiz_passed: graded.correct, concepts: [{ id: item.concept_name, correct: graded.correct }] });
  }

  const prev = lessons[lessonIndex - 1];
  const next = lessons[lessonIndex + 1];
  const nextLocked = next ? view.sections[next.id]?.status === "locked" : false;
  const passed = !!view.sections[sid]?.quiz_passed;
  const mode = view.mode;

  // A section-quiz attempt finished: the backend awards XP, unlocks the next lesson and returns the module result.
  async function onQuizComplete(r: QuizCompletion) {
    setError("");
    log("quiz complete", sid, r.score, r.passed, "attempt", r.attempts);
    setMastery(Object.fromEntries(r.concepts.map((c) => [c.id, c.correct ? 1 : 0] as const)));
    const res = await report(sid, {
      read_pct: 100, quiz_kind: "final", has_quiz: true, quiz_score: r.score, quiz_passed: r.passed,
      concepts: r.concepts.map((c) => ({ id: c.name, correct: c.correct })),
      time_spent_sec: Math.round((Date.now() - started.current) / 1000),
    });
    if (view.server && !res) {
      logError("quiz report failed", sid);
      setError(t("reader.saveFailed"));
    }
  }

  function skipQuizNow() {
    skipQuiz(docId, sid);
    router.push(next ? `/doc/${docId}/section/${next.id}` : `/doc/${docId}`);
  }

  // "Back to the comic panel" from a wrong answer: jump to the panel by its id.
  function openPanel(panelId: string) {
    const at = strips.findIndex((st) => st.panels.some((x) => x.panel.id === panelId));
    if (at < 0) return;
    goto(at);
    setTimeout(() => document.getElementById(`panel-${chapter.panels.findIndex((x) => x.id === panelId)}`)?.scrollIntoView({ behavior: reduce ? "instant" : "smooth", block: "center" }), 60);
  }

  const tap = (dir: 1 | -1) => (settings.invert ? -dir : dir);
  const pct = Math.round((Math.min(cur, total) / total) * 100);
  const moduleRef = useRef<HTMLDivElement>(null);
  const closeModule = () => {
    clearModuleResult();
    // The quiz button that had focus is gone by now: hand focus back to the quiz heading.
    requestAnimationFrame(() => { const h = document.getElementById("section-quiz-title"); if (h) { h.tabIndex = -1; h.focus(); } });
  };
  useFocusTrap(moduleRef, !!moduleResult, closeModule);
  const guideRef = useRef<HTMLDivElement>(null);
  const closeGuide = () => { setGuide(false); setReader({ guideSeen: true }); };
  useFocusTrap(guideRef, guide, closeGuide);
  const nextModule = moduleResult ? mods[mods.findIndex((m) => m.id === moduleResult.module_id) + 1] : undefined;
  const endPage = (
    <section id="end" data-page={total} aria-label={t("reader.endLabel")} className="mx-auto max-w-2xl space-y-5 py-6">
      <div className="card p-6 text-center text-ink">
        <p className="text-sm font-bold uppercase text-brand">{t("reader.endLabel")}</p>
        <h2 className="text-3xl font-bold outline-offset-4" tabIndex={-1}>{section.title}</h2>
      </div>
      <Concepts chapter={chapter} mastery={mastery} docId={docId} onSource={(c) => setPeek({ ...c, sectionId: sid })} />
      <div className="rounded-xl bg-white p-3 text-ink empty:hidden"><ConceptChips documentId={docId} sectionId={sid} /></div>
      <div className="text-ink">
        <Quiz
          key={chapter.chapter_id}
          chapterId={chapter.chapter_id}
          mode={mode === "mandatory" ? "gated" : "free"}
          onComplete={onQuizComplete}
          onSkip={skipQuizNow}
          onOpenPanel={openPanel}
          reviewChapterIds={reviewIds}
          onOpenPage={(page, sectionId, quote) => setPeek({ page, quote, sectionId: sectionId ?? sid, label: `p.${page}` })}
        />
      </div>
      {error && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 font-bold text-red-800">{error}</p>}
      <div role="status" className="card border-2 border-brand p-5 text-ink">
        {chapter.validation.status === "warnings" && <p className="mb-3 text-xs text-muted">{t("reader.simplified")}</p>}
        {chapter.arc?.hook && <p className="mb-3 rounded-lg bg-sky p-3 font-bold text-brand">{t("reader.hook", { hook: chapter.arc.hook })}</p>}
        {next ? (
          <>
            <p className="font-bold">{nextLocked ? t("reader.nextLocked", { title: next.title }) : passed && mode === "mandatory" ? t("reader.nextUnlocked", { title: next.title }) : t("reader.upNext", { title: next.title })}</p>
            {!nextLocked && next.status !== "ready" && <p className="mt-1 text-sm text-muted">{t("reader.nextNotDrawn")}</p>}
          </>
        ) : (
          <p className="font-bold">{t("reader.lastLesson")}</p>
        )}
        <div className="mt-3 flex flex-wrap gap-3">
          {next && !nextLocked && <Link href={`/doc/${docId}/section/${next.id}`} className="btn btn-primary">{next.status === "ready" ? t("reader.nextLesson", { title: next.title }) : t("reader.generateNext", { title: next.title })}</Link>}
          <Link href={`/doc/${docId}`} className="btn btn-outline">{t("common.backSeries")}</Link>
        </div>
      </div>
    </section>
  );

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-ink text-white">
      <div className="flex flex-wrap items-center gap-2 border-b border-white/15 px-3 py-2">
        <Link href={`/doc/${docId}`} className="rounded-lg px-3 py-1.5 font-bold hover:bg-white/10" aria-label={t("common.backSeries")}>←</Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate font-bold">{chapter.title}</h1>
          <p className="truncate text-xs text-white/70">{t("reader.lessonOf", { n: lessonIndex + 1, total: lessons.length, title: section.title })}</p>
        </div>
        <Link href={`/doc/${docId}/section/${prev?.id ?? sid}`} aria-disabled={!prev} className={`rounded-lg px-3 py-1.5 text-sm font-bold ${prev ? "hover:bg-white/10" : "pointer-events-none opacity-30"}`}>{t("reader.prev")}</Link>
        <Link href={nextLocked || !next ? `/doc/${docId}/section/${sid}` : `/doc/${docId}/section/${next.id}`} aria-disabled={!next || nextLocked} title={nextLocked ? t("reader.unlockTitle") : undefined} className={`rounded-lg px-3 py-1.5 text-sm font-bold ${next && !nextLocked ? "hover:bg-white/10" : "pointer-events-none opacity-30"}`}>{t("reader.next")}</Link>
        <Link href={`/doc/${docId}/read?page=${chapter.source_pages?.[0] ?? section.page_start}`} className="hidden rounded-lg px-3 py-1.5 text-sm font-bold hover:bg-white/10 sm:block">{t("reader.original", { page: chapter.source_pages?.[0] ?? section.page_start })}</Link>
        <ViewModeToggle tone="dark" />
        <ReadingSettings tone="dark" />
        <button type="button" aria-expanded={menu} onClick={() => setMenu((m) => !m)} className="rounded-lg px-3 py-1.5 text-sm font-bold hover:bg-white/10">{t("reader.settings")}</button>
      </div>
      <div className="px-3 py-1.5">
        <ProgressBar value={cur} max={total} label={t("reader.progressLabel", { pct })} />
      </div>
      {menu && (
        <div role="dialog" aria-label={t("reader.settingsTitle")} className="absolute right-3 top-14 z-10 w-72 space-y-3 rounded-xl bg-white p-4 text-ink shadow-2xl">
          <fieldset>
            <legend className="font-bold">{t("reader.modeLegend")}</legend>
            {(["scroll", "paged"] as const).map((v) => (
              <label key={v} className="mt-1 flex gap-2"><input type="radio" name="view" checked={settings.view === v} onChange={() => { setReader({ view: v }); scrolled.current = false; }} />{v === "scroll" ? t("reader.scroll") : t("reader.paged")}</label>
            ))}
          </fieldset>
          <label className="flex gap-2"><input type="checkbox" checked={settings.taps} onChange={(e) => setReader({ taps: e.target.checked })} />{t("reader.taps")}</label>
          <label className="flex gap-2"><input type="checkbox" checked={settings.invert} disabled={!settings.taps} onChange={(e) => setReader({ invert: e.target.checked })} />{t("reader.invert")}</label>
          <button type="button" onClick={() => { setReader({ guideSeen: false }); setGuide(true); setMenu(false); }} className="text-sm font-bold text-brand underline">{t("reader.showGuide")}</button>
          <button type="button" onClick={() => setMenu(false)} className="btn btn-outline block w-full py-1.5">{t("reader.done")}</button>
        </div>
      )}

      <div id="reader-scroll" className="relative min-h-0 flex-1 overflow-y-auto bg-[#fbf7ee] px-3 py-5 text-ink">
        {textMode ? (
          <div className="space-y-6">
            <TextModeChapter chapter={chapter} docId={docId} />
            {endPage}
          </div>
        ) : settings.view === "scroll" ? (
          <div className="space-y-6">
            {strips.map((strip, i) => (
              <div key={strip.id}>
                <ComicStrip strip={strip} number={i} chapter={chapter} eager={i < 2} onSource={(c) => setPeek({ ...c })} />
                {practice[i] && <div className="mx-auto mt-4 max-w-md text-ink"><InlineCheck chapterId={chapter.chapter_id} question={practice[i]} reveal={cur > i} onAnswer={(a, g) => onPractice(practice[i], g)} /></div>}
              </div>
            ))}
            {endPage}
          </div>
        ) : cur < total ? (
          <div className="flex min-h-full items-center">
            <div className="w-full" aria-live="polite">
              <ComicStrip key={strips[cur].id} strip={strips[cur]} number={cur} chapter={chapter} eager onSource={(c) => setPeek({ ...c })} />
              {practice[cur] && <div className="mx-auto mt-4 max-w-md text-ink"><InlineCheck key={practice[cur].id} chapterId={chapter.chapter_id} question={practice[cur]} onAnswer={(a, g) => onPractice(practice[cur], g)} /></div>}
            </div>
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
          <button type="button" onClick={() => goto(cur - 1)} disabled={cur <= 0} className="rounded-lg px-4 py-1.5 font-bold hover:bg-white/10 disabled:opacity-30">{t("reader.prevBtn")}</button>
          <span aria-live="polite">{cur < total ? t("reader.stripOf", { n: cur + 1, total }) : t("reader.endLabel")}</span>
          <button type="button" onClick={() => goto(cur + 1)} disabled={cur >= total} className="rounded-lg px-4 py-1.5 font-bold hover:bg-white/10 disabled:opacity-30">{t("reader.nextBtn")}</button>
        </footer>
      )}

      {peek && <CitationPeek documentId={docId} citation={peek} onClose={() => setPeek(null)} onOpenFull={(c) => router.push(`/doc/${docId}/read?page=${c.page}${c.quote ? `&highlight=${encodeURIComponent(c.quote.slice(0, 200))}` : ""}`)} />}

      {guide && (
        <div ref={guideRef} role="dialog" aria-modal="true" tabIndex={-1} aria-label={t("reader.guideTitle")} onClick={closeGuide} className="absolute inset-0 z-20 grid grid-cols-[1fr_2fr_1fr] bg-black/70 text-center text-lg font-bold">
          <div className="flex items-center justify-center bg-brand/40">{settings.invert ? t("reader.guideNext") : t("reader.guidePrev")}</div>
          <div className="flex items-center justify-center">{t("reader.tapStart")}<br />{t("reader.arrowsToo")}</div>
          <div className="flex items-center justify-center bg-brand/40">{settings.invert ? t("reader.guidePrev") : t("reader.guideNext")}</div>
        </div>
      )}

      {moduleResult && (
        <div ref={moduleRef} role="dialog" aria-modal="true" aria-label={t("reader.moduleDone")} tabIndex={-1} className="absolute inset-0 z-[60] overflow-auto bg-white/95 p-4 pt-12 text-ink">
          <div className="mx-auto mb-3 flex max-w-xl justify-end">
            <button type="button" onClick={closeModule} className="btn btn-outline !py-1.5" aria-label={t("reader.closeResult")}>{t("reader.closeResult")}</button>
          </div>
          <ModuleResult
            result={moduleResult}
            continueLabel={nextModule ? t("reader.nextModule") : t("common.backSeries")}
            onContinue={() => { clearModuleResult(); router.push(nextModule ? `/doc/${docId}/section/${nextModule.lessons[0].id}` : `/doc/${docId}`); }}
            onReview={() => { clearModuleResult(); router.push(`/doc/${docId}`); }}
          />
        </div>
      )}

      <RewardLayer result={lastResult} titles={titles} onOpenSection={(id) => router.push(`/doc/${docId}/section/${id}`)} onClear={clearResult} />
    </div>
  );
}
