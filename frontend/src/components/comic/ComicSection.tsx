"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import Choice, { GENRES, LEVELS } from "@/components/Choice";
import { useContentLang, useT } from "@/i18n/useI18n";
import type { Key } from "@/i18n/dict";
import { useDoc } from "@/components/doc/DocContext";
import { generateSection, getSectionChapter } from "@/lib/docs-api";
import { buildModules, lessonsOf, unlockHint } from "@/lib/learning";
import { useLearning } from "@/lib/useLearning";
import { logError } from "@/lib/log";
import type { SectionChapter } from "@/lib/types";
import ComicReader from "./ComicReader";
import JobProgress from "./JobProgress";
import { rememberJob, savedJob } from "@/lib/jobs";

export default function ComicSection() {
  const { id, sid } = useParams<{ id: string; sid: string }>();
  const { doc, reload, setStatus } = useDoc();
  const section = doc.sections.find((s) => s.id === sid);
  const mods = useMemo(() => buildModules(doc), [doc]);
  const lessons = useMemo(() => lessonsOf(mods), [mods]);
  const learning = useLearning(doc, id);
  const view = learning.view;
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
      .then((c) => { if (live) { setChapter(c); setLoadError(c ? "" : "missing"); } })
      .catch((e) => { logError("chapter load failed", e); if (live) setLoadError(e instanceof Error ? e.message : "load"); });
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
    return <Page><p role="alert" className="font-bold text-red-800">{t("comic.missing")} <Link href={`/doc/${id}`} className="underline">{t("common.backSeries")}</Link></p></Page>;
  }
  if (state === "locked") {
    return (
      <Page>
        <h1 className="text-3xl font-bold">🔒 {section.title}</h1>
        <p className="mt-2 text-lg">{view.hints[sid] ?? unlockHint(doc, mods, sid)}</p>
        <p className="mt-1 text-sm text-muted">{t("comic.lockedHint")}</p>
      </Page>
    );
  }
  if (status === "ready" && chapter) {
    return <ComicReader key={chapter.chapter_id} docId={id} sid={sid} chapter={chapter} lessonIndex={lessons.findIndex((l) => l.id === sid)} learning={learning} />;
  }
  if (status === "ready") {
    return (
      <Page>
        <h1 className="text-3xl font-bold">{section.title}</h1>
        {loadError ? (
          <p role="alert" className="mt-4 rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">{loadError === "missing" ? t("comic.chapterMissing") : loadError === "load" ? t("comic.loadFailed") : loadError} <button type="button" onClick={() => setAttempt((a) => a + 1)} className="ml-2 underline">{t("common.retry")}</button></p>
        ) : (
          <div aria-busy="true" className="mt-4 h-48 animate-pulse rounded-2xl bg-soft"><span className="sr-only">{t("comic.loading")}</span></div>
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
          <p className="text-xl font-bold">{t("comic.drawing")}</p>
          <p className="mt-1 text-muted">{t("comic.drawingHint")}</p>
          <div className="mt-4 h-2 overflow-hidden rounded-full bg-line"><div className="h-full w-1/3 rounded-full bg-brand motion-safe:animate-pulse" /></div>
          <div className="mt-4 flex gap-3">
            <Link href={`/doc/${id}/read?page=${section.page_start}`} className="btn btn-outline">{t("comic.readMeanwhile")}</Link>
            <Link href={`/doc/${id}`} className="btn btn-outline">{t("common.backSeries")}</Link>
          </div>
        </div>}
      </Page>
    );
  }
  return (
    <Page>
      <h1 className="text-3xl font-bold">{section.title}</h1>
      <p className="mt-1 text-muted">{t("comic.meta", { a: section.page_start, b: section.page_end, m: Math.max(1, Math.round(section.word_count / 220)) })}</p>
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
  const t = useT();
  return (
    <div className="wrap my-8 max-w-3xl">
      <Link href={`/doc/${id}`} className="text-sm font-bold text-brand hover:underline">← {t("common.backSeries")}</Link>
      <div className="mt-4">{children}</div>
    </div>
  );
}
