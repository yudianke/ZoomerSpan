"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { useDoc } from "@/components/doc/DocContext";
import StatusDot from "@/components/doc/StatusDot";
import { figureSrc, getPage, pageImageSrc, prefetchPage } from "@/lib/docs-api";
import { log, logError } from "@/lib/log";
import { modeSnapshot, subscribeMode } from "@/lib/mode";
import { updateProgress, useDocProgress } from "@/lib/progress";
import { sectionForPage } from "@/lib/sections";
import type { PageData, PageFigure } from "@/lib/types";
import FigureViewer from "./FigureViewer";

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3];
const BASE_WIDTH = 720;
// figure id -> page, learned as pages load, so a reference to another page can offer "Go to page".
const figurePage = new Map<string, number>();

type Loaded = PageData & { image?: string };

export default function OriginalReader() {
  const { id } = useParams<{ id: string }>();
  const { doc } = useDoc();
  const router = useRouter();
  const search = useSearchParams();
  const progress = useDocProgress(id);
  const mode = useSyncExternalStore(subscribeMode, modeSnapshot, () => null);

  const total = doc.page_count;
  const page = Math.min(total, Math.max(1, Number(search.get("page")) || progress?.lastPage || 1));
  const zoom = progress?.zoom ?? 1;
  const highlight = search.get("highlight") ?? "";
  const [view, setView] = useState<"page" | "text">(highlight ? "text" : "page");
  const [data, setData] = useState<{ n: number; page: Loaded } | null>(null);
  const [failed, setFailed] = useState<{ n: number; message: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [imgState, setImgState] = useState<{ key: string; state: "ok" | "error" } | null>(null);
  const [figure, setFigure] = useState<{ fig: PageFigure; src: string; label: string } | null>(null);
  const [jump, setJump] = useState("");

  const scale = zoom > 1.25 ? 2.5 : 1.5;
  const section = sectionForPage(doc.sections, page);

  const go = useCallback((n: number) => {
    const next = Math.min(total, Math.max(1, n));
    router.replace(`/doc/${id}/read?page=${next}`, { scroll: false });
  }, [id, router, total]);

  const setZoom = useCallback((z: number) => {
    const clamped = ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, ZOOMS.indexOf(z)))] ?? 1;
    updateProgress(id, (p) => { p.zoom = clamped; });
  }, [id]);

  // Load the page, remember it, and warm its neighbours.
  useEffect(() => {
    let cancelled = false;
    log("original page", id, page);
    updateProgress(id, (p) => { p.lastPage = page; p.lastMode = "original"; });
    getPage(id, page)
      .then((p) => {
        if (cancelled) return;
        p.figures.forEach((f) => figurePage.set(f.id, page));
        setData({ n: page, page: p });
        setFailed(null);
      })
      .catch((e) => {
        logError("page load failed", id, page, e);
        if (!cancelled) setFailed({ n: page, message: e instanceof Error ? e.message : "Could not load this page." });
      });
    for (const d of [1, -1, 2]) if (page + d >= 1 && page + d <= total) prefetchPage(id, page + d, scale);
    return () => { cancelled = true; };
  }, [id, page, total, scale, attempt]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [role=dialog]") || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "ArrowRight" || e.key === "PageDown") go(page + 1);
      else if (e.key === "ArrowLeft" || e.key === "PageUp") go(page - 1);
      else if (e.key === "Home") go(1);
      else if (e.key === "End") go(total);
      else if (e.key === "+" || e.key === "=") setZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + 1)]);
      else if (e.key === "-") setZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(zoom) - 1)]);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, page, total, zoom, setZoom]);

  const current = data?.n === page ? data.page : null;
  const error = failed?.n === page ? failed.message : "";

  function openFigure(figureId: string) {
    const known = current?.figures.find((f) => f.id === figureId);
    const fig = known ?? { id: figureId };
    log("open figure", figureId);
    setFigure({ fig, src: figureSrc(figureId, fig.url), label: known?.caption?.split(":")[0] ?? "Figure" });
  }

  const imgKey = `${page}:${scale}:${attempt}`;
  const imgSrc = mode === "mock" ? current?.image : pageImageSrc(id, page, scale);
  const imgBroken = imgState?.key === imgKey && imgState.state === "error";
  const imgLoaded = imgState?.key === imgKey && imgState.state === "ok";
  const alt = current ? `Page ${page}: ${current.blocks.filter((b) => b.type !== "caption").map((b) => b.text).join(" ").slice(0, 240)}` : `Page ${page}`;

  return (
    <div className="mx-auto max-w-5xl px-4 py-4">
      <div role="toolbar" aria-label="Page controls" className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => go(page - 1)} disabled={page <= 1} className="btn btn-outline px-3 py-1.5" aria-label="Previous page">←</button>
        <form className="flex items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); const n = Number(jump); if (n) go(n); setJump(""); }}>
          <label className="sr-only" htmlFor="jump">Jump to page</label>
          <input id="jump" inputMode="numeric" value={jump} onChange={(e) => setJump(e.target.value.replace(/\D/g, ""))} placeholder={String(page)} className="w-16 rounded-lg border border-line px-2 py-1.5 text-center" />
          <span className="text-muted">/ {total}</span>
        </form>
        <button type="button" onClick={() => go(page + 1)} disabled={page >= total} className="btn btn-outline px-3 py-1.5" aria-label="Next page">→</button>
        <span className="mx-2 hidden h-6 border-l border-line sm:block" />
        <button type="button" onClick={() => setZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(zoom) - 1)])} disabled={zoom <= ZOOMS[0]} className="btn btn-outline px-3 py-1.5" aria-label="Zoom out">−</button>
        <span className="w-12 text-center text-sm tabular-nums" aria-live="polite">{Math.round(zoom * 100)}%</span>
        <button type="button" onClick={() => setZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + 1)])} disabled={zoom >= ZOOMS[ZOOMS.length - 1]} className="btn btn-outline px-3 py-1.5" aria-label="Zoom in">+</button>
        <div role="group" aria-label="View" className="ml-auto flex gap-1 rounded-full border border-line p-1 text-sm">
          {(["page", "text"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={`rounded-full px-3 py-1 font-bold capitalize ${view === v ? "bg-ink text-white" : "text-muted hover:bg-soft"}`}>{v === "page" ? "Page image" : "Text"}</button>
          ))}
        </div>
      </div>

      {section && (
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl bg-sky px-4 py-2.5">
          <p className="min-w-0 flex-1 truncate"><span className="text-sm text-muted">Section</span> <strong>{section.title}</strong> <span className="text-sm text-muted">· pp. {section.page_start}–{section.page_end}</span></p>
          <StatusDot status={section.status} withLabel />
          <Link href={`/doc/${id}/section/${section.id}`} className="btn btn-primary px-4 py-1.5">
            {section.status === "ready" ? "Read as comic" : "Make this a comic"}
          </Link>
        </div>
      )}

      <div className="mt-4">
        {error ? (
          <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
            {error} <button type="button" onClick={() => { setFailed(null); setAttempt((a) => a + 1); }} className="ml-2 underline">Retry</button>
          </p>
        ) : view === "page" ? (
          <div className="overflow-auto rounded-xl border border-line bg-soft p-3" style={{ maxHeight: "calc(100dvh - 15rem)" }}>
            <div className="relative mx-auto" style={{ width: zoom <= 1 ? `min(100%, ${BASE_WIDTH * zoom}px)` : BASE_WIDTH * zoom }}>
              {!imgLoaded && !imgBroken && <div aria-hidden className="absolute inset-0 animate-pulse rounded bg-line/60" style={{ aspectRatio: "3 / 4" }} />}
              {imgSrc && !imgBroken && (
                // eslint-disable-next-line @next/next/no-img-element -- backend-rendered page, size depends on zoom
                <img key={imgKey} src={imgSrc} alt={alt} onLoad={() => setImgState({ key: imgKey, state: "ok" })} onError={() => { logError("page image failed", page); setImgState({ key: imgKey, state: "error" }); }} className="relative w-full max-w-none rounded bg-white shadow" style={{ minHeight: imgLoaded ? undefined : 200 }} />
              )}
              {imgBroken && (
                <p role="alert" className="relative rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
                  The page image did not load. <button type="button" onClick={() => setAttempt((a) => a + 1)} className="ml-2 underline">Retry</button>
                </p>
              )}
            </div>
          </div>
        ) : (
          <article aria-busy={!current} className="card mx-auto max-w-2xl space-y-3 p-6 leading-relaxed">
            {!current && <div className="h-48 animate-pulse rounded bg-soft" />}
            {current?.blocks.map((b, i) => <Block key={i} block={b} refs={current.references} onFigure={openFigure} highlight={highlight} />)}
          </article>
        )}

        {current && current.references.length + current.figures.length > 0 && (
          <section aria-label="Figures on this page" className="mt-4">
            <h2 className="text-sm font-bold text-muted">Figures and references</h2>
            <ul className="mt-2 flex flex-wrap gap-2">
              {Array.from(new Map([...current.figures.map((f) => [f.id, f.caption?.split(":")[0] ?? "Figure"] as const), ...current.references.map((r) => [r.target_figure_id, r.text] as const)])).map(([fid, label]) => (
                <li key={fid}>
                  <button type="button" onClick={() => openFigure(fid)} className="rounded-full border border-brand px-3 py-1 text-sm font-bold text-brand hover:bg-sky">{label}</button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      <p className="mt-4 text-center text-xs text-muted">Arrow keys turn pages · + / − zoom</p>
      {figure && (
        <FigureViewer
          src={figure.src}
          caption={figure.fig.caption}
          label={figure.label}
          docId={id}
          page={figurePage.get(figure.fig.id) !== page ? figurePage.get(figure.fig.id) : undefined}
          onClose={() => setFigure(null)}
        />
      )}
    </div>
  );
}

function Block({ block, refs, onFigure, highlight }: { block: PageData["blocks"][number]; refs: PageData["references"]; onFigure: (id: string) => void; highlight: string }) {
  if (block.type === "heading") return <h2 className="text-2xl font-bold">{block.text}</h2>;
  if (block.type === "caption") return <p className="border-l-4 border-line pl-3 text-sm italic text-muted">{block.text}</p>;
  const texts = [...new Set(refs.map((r) => r.text))].sort((a, b) => b.length - a.length);
  const hl = highlight && block.text.toLowerCase().includes(highlight.toLowerCase()) ? block.text.toLowerCase().indexOf(highlight.toLowerCase()) : -1;
  if (hl >= 0) {
    return (
      <p>
        {block.text.slice(0, hl)}
        <mark className="rounded bg-amber-200 px-0.5">{block.text.slice(hl, hl + highlight.length)}</mark>
        {block.text.slice(hl + highlight.length)}
      </p>
    );
  }
  if (!texts.length) return <p>{block.text}</p>;
  const re = new RegExp(`(${texts.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`);
  return (
    <p>
      {block.text.split(re).map((part, i) => {
        const ref = refs.find((r) => r.text === part);
        return ref ? (
          <button key={i} type="button" onClick={() => onFigure(ref.target_figure_id)} className="font-bold text-brand underline decoration-dotted">{part}</button>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        );
      })}
    </p>
  );
}
