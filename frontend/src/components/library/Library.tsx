"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import Cover from "@/components/Cover";
import { ContinueLearning, ProgressBar } from "@/components/progress";
import { getProgress, type DocumentProgress } from "@/lib/api/progress";
import { getMode } from "@/lib/mode";
import { useT } from "@/i18n/useI18n";
import { archiveDocument, listDocuments, renameDocument, restoreDocument } from "@/lib/docs-api";
import { log, logError } from "@/lib/log";
import { useAllProgress } from "@/lib/progress";
import type { DocSummary } from "@/lib/types";
import CardMenu from "./CardMenu";
import InlineRename from "./InlineRename";
import UndoToast from "./UndoToast";
import UploadCard from "./UploadCard";

const newestFirst = (a: DocSummary, b: DocSummary) => (b.created_at ?? "").localeCompare(a.created_at ?? "");

export default function Library() {
  const t = useT();
  const [docs, setDocs] = useState<DocSummary[] | null>(null);
  const [archived, setArchived] = useState<DocSummary[]>([]);
  const [showArchived, setShowArchived] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [undo, setUndo] = useState<DocSummary | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const progress = useAllProgress();
  const [server, setServer] = useState<Record<string, DocumentProgress>>({});

  const load = useCallback(async () => {
    setError("");
    try {
      const list = await listDocuments();
      log("library loaded", list.length, "documents");
      setDocs(list);
      listDocuments(true).then(setArchived).catch((e) => logError("archived list failed", e)); // older backends: no shelf of removed documents
    } catch (e) {
      logError("library load failed", e);
      setError(e instanceof Error ? e.message : t("library.loadFailed"));
    }
  }, [t]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch on mount
    void load();
  }, [load]);

  const fail = (what: string, e: unknown) => {
    logError(what, e);
    setNotice(t("library.actionFailed"));
  };

  const remove = async (d: DocSummary) => {
    setNotice("");
    setDocs((cur) => cur && cur.filter((x) => x.id !== d.id));
    setArchived((cur) => [d, ...cur.filter((x) => x.id !== d.id)].sort(newestFirst));
    setUndo(d);
    try { await archiveDocument(d.id); } catch (e) {
      fail("remove failed", e);
      setUndo(null);
      setArchived((cur) => cur.filter((x) => x.id !== d.id));
      setDocs((cur) => cur && [...cur, d].sort(newestFirst));
    }
  };

  const restore = async (d: DocSummary) => {
    setNotice("");
    setUndo((u) => (u?.id === d.id ? null : u));
    setArchived((cur) => cur.filter((x) => x.id !== d.id));
    setDocs((cur) => cur && [...cur, d].sort(newestFirst));
    try { await restoreDocument(d.id); } catch (e) {
      fail("restore failed", e);
      setDocs((cur) => cur && cur.filter((x) => x.id !== d.id));
      setArchived((cur) => [d, ...cur].sort(newestFirst));
    }
  };

  const rename = async (d: DocSummary, title: string) => {
    const stored = await renameDocument(d.id, title);
    setDocs((cur) => cur && cur.map((x) => (x.id === d.id ? { ...x, title: stored } : x)));
    setRenaming(null);
  };

  // Server progress per document (the backend is the source of truth; the local store is only the fallback below).
  useEffect(() => {
    if (!docs?.length) return;
    let live = true;
    void getMode().then((mode) => {
      if (mode !== "real") return;
      return Promise.all(docs.slice(0, 24).map((d) => getProgress(d.id).then((p) => [d.id, p] as const).catch(() => null))).then((rows) => {
        if (live) setServer(Object.fromEntries(rows.filter((r) => !!r)));
      });
    });
    return () => { live = false; };
  }, [docs]);

  // "Continue learning": the document touched most recently that still has a lesson to do.
  const resume = docs
    ?.map((d) => ({ d, sp: server[d.id], at: progress[d.id]?.updatedAt ?? 0 }))
    .filter((x) => x.sp?.current_section_id && x.sp.overall && x.sp.overall.completed < x.sp.overall.total && (x.sp.overall.completed > 0 || x.at > 0))
    .sort((a, b) => b.at - a.at)[0];

  return (
    <div className="wrap my-8">
      <h1 className="text-4xl font-bold">{t("library.title")}</h1>
      <p className="mt-1 text-muted">{t("library.intro")}</p>
      {error && (
        <p role="alert" className="mt-4 rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
          {error} <button type="button" onClick={load} className="ml-2 underline">{t("library.retry")}</button>
        </p>
      )}
      {notice && <p role="alert" className="mt-4 rounded-lg border border-red-300 bg-red-50 p-3 font-bold text-red-800">{notice}</p>}
      {resume && (
        <div className="mt-6">
          <ContinueLearning documentTitle={resume.d.title} percent={resume.sp.overall?.percent ?? 0} href={`/doc/${resume.d.id}/section/${resume.sp.current_section_id}`} />
        </div>
      )}
      <ul aria-label={t("library.documents")} aria-busy={!docs && !error} className="mt-6 grid grid-cols-2 gap-5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {!docs && !error && [0, 1, 2].map((i) => <li key={i} className="aspect-3/4 animate-pulse rounded-xl bg-soft" />)}
        {docs?.map((d) => {
          const p = progress[d.id];
          const sp = server[d.id];
          const done = sp?.overall?.completed ?? Object.values(p?.sections ?? {}).filter((s) => (s.readPct ?? 0) >= 1 && s.quiz?.correct).length;
          return (
            <li key={d.id} className="group/card relative">
              <Link href={`/doc/${d.id}`} className="group block">
                <Cover title={d.title} src={d.cover_url} color={d.cover_color} className="transition group-hover:-translate-y-1 group-hover:shadow-xl" />
                {renaming !== d.id && <p className="mt-2 truncate font-bold group-hover:text-brand" title={d.title}>{d.title}</p>}
                <p className="text-sm text-muted">{t("library.meta", { pages: d.page_count, lessons: d.section_count })}</p>
                <ProgressBar completed={done} total={d.section_count} label={t("library.progress", { title: d.title, done, total: d.section_count })} showCount={false} />
                <p className="mt-1 text-xs text-muted">{p?.lastMode === "comic" && p.lastSectionId ? t("library.continue") : p?.lastPage ? t("library.lastRead", { page: p.lastPage }) : t("library.new")}</p>
              </Link>
              {renaming === d.id && (
                <div className="mt-2">
                  <InlineRename value={d.title} onSave={(title) => rename(d, title)} onCancel={() => setRenaming(null)} />
                </div>
              )}
              <CardMenu title={d.title} onRename={() => setRenaming(d.id)} onRemove={() => void remove(d)} />
            </li>
          );
        })}
        <li className="col-span-2 sm:col-span-1 sm:col-start-auto">
          <UploadCard />
        </li>
      </ul>
      {archived.length > 0 && (
        <section className="mt-10">
          <h2 className="text-lg font-bold">
            <button type="button" aria-expanded={showArchived} aria-controls="archived-list" onClick={() => setShowArchived((v) => !v)} className="flex items-center gap-2 rounded-lg px-1 hover:text-brand">
              <span aria-hidden="true" className={`inline-block transition ${showArchived ? "rotate-90" : ""}`}>▸</span>
              {t("library.archived", { n: archived.length })}
            </button>
          </h2>
          {showArchived && (
            <ul id="archived-list" className="mt-3 divide-y divide-line rounded-xl border border-line">
              {archived.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <span className="min-w-0">
                    <span className="block truncate font-bold" title={d.title}>{d.title}</span>
                    <span className="text-sm text-muted">{t("library.meta", { pages: d.page_count, lessons: d.section_count })}</span>
                  </span>
                  <button type="button" onClick={() => void restore(d)} className="shrink-0 rounded-lg border border-brand px-3 py-1 text-sm font-bold text-brand hover:bg-sky">{t("library.restore")}</button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {undo && <UndoToast key={undo.id} onUndo={() => void restore(undo)} onDone={() => setUndo(null)} />}
    </div>
  );
}
