"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { figureImageUrl, pageImageUrl, type DocumentMeta, type PageData, type PageFigure } from "@/lib/api/pages";
import { findFigure, loadDoc, loadPage, peekPage, prefetchAround, searchPages } from "./pageCache";
import PageView from "./PageView";
import Thumbnails from "./Thumbnails";
import type { PageReaderProps } from "./types";

const DEFAULT_ASPECT = 612 / 792;
const PAD = 16;
const MIN_ZOOM = 0.3; // relative to fit-width
const MAX_ZOOM = 5;
const SCALES = [1, 1.5, 2, 3]; // backend accepts scale 0.5..3

const DESKTOP = "(min-width: 768px)";
const subscribeDesktop = (cb: () => void) => {
  const m = window.matchMedia(DESKTOP);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
};

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
type Mode = "width" | "page" | "custom";

export default function PageReader({ documentId, page, onPageChange, highlight, onFigureSelect, compact = false, className = "" }: PageReaderProps) {
  const [meta, setMeta] = useState<DocumentMeta | null>(null);
  const [docError, setDocError] = useState("");
  const [fetched, setFetched] = useState<{ key: string; data?: PageData; error?: string } | null>(null);
  const [mode, setMode] = useState<Mode>(compact ? "width" : "page");
  const [zoom, setZoom] = useState(1); // custom zoom, 1 = fit width
  const [vp, setVp] = useState({ w: 800, h: 600 });
  const isDesktop = useSyncExternalStore(subscribeDesktop, () => window.matchMedia(DESKTOP).matches, () => false);
  const [thumbsPref, setThumbsOpen] = useState<boolean | null>(null); // null = follow screen size
  const thumbsOpen = !compact && (thumbsPref ?? isDesktop);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [notFound, setNotFound] = useState(false);
  const [typed, setTyped] = useState<string | null>(null); // null = show the current page number
  const pageInput = typed ?? String(page);
  const setPageInput = (v: string) => setTyped(v);
  const [modal, setModal] = useState<PageFigure | null>(null);
  const [active, setActive] = useState<{ id: string; page: number } | null>(null);
  const [imgScale, setImgScale] = useState(1);

  const viewport = useRef<HTMLDivElement>(null);
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null); // last known page size (pts)
  const anchor = useRef<{ fx: number; fy: number } | null>(null);
  const effZoom = useRef(1);
  const count = meta?.page_count ?? 0;

  // ---- document + page data -------------------------------------------------
  useEffect(() => {
    let alive = true;
    loadDoc(documentId)
      .then((m) => alive && (setMeta(m), setDocError("")))
      .catch((e) => {
        console.error("[zs] page-reader document load failed", e);
        if (alive) setDocError("Could not load this document.");
      });
    return () => {
      alive = false;
    };
  }, [documentId]);

  useEffect(() => {
    let alive = true;
    const key = `${documentId}:${page}`;
    if (!peekPage(documentId, page)) {
      loadPage(documentId, page)
        .then((d) => alive && setFetched({ key, data: d }))
        .catch((e) => {
          console.error("[zs] page-reader page load failed", page, e);
          if (alive) setFetched({ key, error: `Could not load page ${page}.` });
        });
    }
    return () => {
      alive = false;
    };
  }, [documentId, page]);

  const pageKey = `${documentId}:${page}`;
  const data = peekPage(documentId, page) ?? (fetched?.key === pageKey ? fetched.data : undefined);
  const error = docError || (fetched?.key === pageKey ? (fetched.error ?? "") : "");

  useEffect(() => {
    if (count && (page < 1 || page > count)) onPageChange(clamp(page, 1, count));
  }, [count, page, onPageChange]);

  // ---- geometry -------------------------------------------------------------
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setVp({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  if (data?.width && data?.height && (dims?.w !== data.width || dims?.h !== data.height)) setDims({ w: data.width, h: data.height });
  const a = dims ? dims.w / dims.h : DEFAULT_ASPECT;
  const pageWpts = dims?.w ?? 612;

  const fitW = Math.max(120, vp.w - PAD * 2);
  const fitP = Math.max(120, Math.min(fitW, (vp.h - PAD * 2) * a));
  const width = mode === "width" ? fitW : mode === "page" ? fitP : fitW * zoom;
  const height = width / a;
  useEffect(() => {
    effZoom.current = width / fitW;
  });

  // Image resolution follows zoom, but settles 200ms after the last change so pinch stays smooth.
  useEffect(() => {
    const dpr = typeof window === "undefined" ? 1 : window.devicePixelRatio || 1;
    const need = (width * dpr) / pageWpts;
    const next = SCALES.find((s) => s >= need) ?? SCALES[SCALES.length - 1];
    const t = setTimeout(() => setImgScale(next), 200);
    return () => clearTimeout(t);
  }, [width, pageWpts]);

  const changeZoom = useCallback((next: number | Mode) => {
    const el = viewport.current;
    if (el && el.scrollWidth && el.scrollHeight)
      anchor.current = {
        fx: (el.scrollLeft + el.clientWidth / 2) / el.scrollWidth,
        fy: (el.scrollTop + el.clientHeight / 2) / el.scrollHeight,
      };
    if (typeof next === "number") {
      setMode("custom");
      setZoom(clamp(next, MIN_ZOOM, MAX_ZOOM));
    } else setMode(next);
  }, []);

  useLayoutEffect(() => {
    const el = viewport.current;
    const an = anchor.current;
    if (!el || !an) return;
    el.scrollLeft = an.fx * el.scrollWidth - el.clientWidth / 2;
    el.scrollTop = an.fy * el.scrollHeight - el.clientHeight / 2;
    anchor.current = null;
  }, [width]);

  useLayoutEffect(() => {
    if (viewport.current) viewport.current.scrollTop = 0;
  }, [page]);

  // ---- navigation -----------------------------------------------------------
  const go = useCallback(
    (n: number) => {
      if (!count) return;
      const t = clamp(Math.round(n), 1, count);
      if (t !== page) {
        console.info(`[zs] page-reader go ${page} -> ${t}`);
        onPageChange(t);
      }
    },
    [count, page, onPageChange],
  );

  useEffect(() => {
    if (count) prefetchAround(documentId, page, count, imgScale);
  }, [documentId, page, count, imgScale]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "Escape") return setModal(null);
      if (modal) return;
      const k = e.key;
      if (k === "ArrowRight" || k === "PageDown") go(page + 1);
      else if (k === "ArrowLeft" || k === "PageUp") go(page - 1);
      else if (k === "Home") go(1);
      else if (k === "End") go(count);
      else if (k === "+" || k === "=") changeZoom(effZoom.current * 1.25);
      else if (k === "-") changeZoom(effZoom.current / 1.25);
      else if (k === "0") changeZoom("width");
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, page, count, modal, changeZoom]);

  // Trackpad pinch (ctrl+wheel) and two-finger touch pinch; one-finger swipe turns pages when not zoomed in.
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      changeZoom(effZoom.current * Math.exp(-e.deltaY * 0.01));
    };
    let pinch: { d: number; z: number } | null = null;
    let swipe: { x: number; y: number } | null = null;
    const dist = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    const onStart = (e: TouchEvent) => {
      if (e.touches.length === 2) {
        pinch = { d: dist(e.touches), z: effZoom.current };
        swipe = null;
      } else if (e.touches.length === 1) swipe = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    };
    const onMove = (e: TouchEvent) => {
      if (pinch && e.touches.length === 2) {
        e.preventDefault();
        changeZoom(pinch.z * (dist(e.touches) / pinch.d));
      }
    };
    const onEnd = (e: TouchEvent) => {
      if (pinch) {
        if (e.touches.length < 2) pinch = null;
        return;
      }
      if (swipe && e.changedTouches.length === 1) {
        const dx = e.changedTouches[0].clientX - swipe.x;
        const dy = e.changedTouches[0].clientY - swipe.y;
        const fitted = el.scrollWidth <= el.clientWidth + 1;
        if (fitted && Math.abs(dx) > 70 && Math.abs(dy) < 50) window.dispatchEvent(new CustomEvent("zs-swipe", { detail: dx < 0 ? 1 : -1 }));
      }
      swipe = null;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("touchstart", onStart, { passive: true });
    el.addEventListener("touchmove", onMove, { passive: false });
    el.addEventListener("touchend", onEnd, { passive: true });
    return () => {
      el.removeEventListener("wheel", onWheel);
      el.removeEventListener("touchstart", onStart);
      el.removeEventListener("touchmove", onMove);
      el.removeEventListener("touchend", onEnd);
    };
  }, [changeZoom]);

  useEffect(() => {
    const onSwipe = (e: Event) => go(page + (e as CustomEvent<number>).detail);
    window.addEventListener("zs-swipe", onSwipe);
    return () => window.removeEventListener("zs-swipe", onSwipe);
  }, [go, page]);

  // ---- figures, references, search -----------------------------------------
  const openFigure = useCallback(
    (f: PageFigure) => {
      console.info("[zs] page-reader open figure", f.id);
      setModal(f);
      onFigureSelect?.(f, page);
    },
    [onFigureSelect, page],
  );

  const followReference = useCallback(
    async (figId: string) => {
      console.info("[zs] page-reader follow reference", figId);
      const hit = await findFigure(documentId, figId, page, count || 1, meta?.figures);
      if (!hit) return console.warn("[zs] page-reader reference target not found", figId);
      setActive({ id: figId, page: hit.page });
      onFigureSelect?.(hit.figure, hit.page);
      if (hit.page !== page) onPageChange(hit.page);
      setTimeout(() => setActive((x) => (x?.id === figId ? null : x)), 3500);
    },
    [documentId, page, count, meta, onPageChange, onFigureSelect],
  );

  const q = query.trim();
  const matches = useMemo(() => {
    if (!q || !data) return 0;
    const re = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
    return data.blocks.reduce((n, b) => n + (b.text.match(re)?.length ?? 0), 0);
  }, [q, data]);

  const searchToken = useRef({ cancelled: false });
  const findMatch = useCallback(
    async (dir: 1 | -1) => {
      if (!q || !count) return;
      searchToken.current.cancelled = true;
      const tok = (searchToken.current = { cancelled: false });
      setSearching(true);
      setNotFound(false);
      console.info(`[zs] page-reader search "${q}" dir ${dir} from ${page}`);
      const hit = await searchPages(documentId, q, page, count, dir, tok);
      if (tok.cancelled) return;
      setSearching(false);
      if (hit) go(hit);
      else setNotFound(true);
    },
    [q, count, page, documentId, go],
  );

  const figUrl = modal ? figureImageUrl(documentId, modal.url) : undefined;
  const pct = Math.round((width / pageWpts / (96 / 72)) * 100);
  const btn = "rounded-lg border border-line bg-white px-2.5 py-1.5 text-sm font-semibold text-brand hover:bg-sky disabled:opacity-40 disabled:hover:bg-white";

  return (
    <div className={`flex h-[calc(100dvh-7rem)] min-h-96 w-full flex-col overflow-hidden rounded-2xl border border-line bg-white ${className}`} data-testid="page-reader">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-white px-3 py-2">
        <button type="button" className={`${btn} md:hidden ${compact ? "hidden" : ""}`} onClick={() => setThumbsOpen(!thumbsOpen)} aria-pressed={thumbsOpen} aria-label="Toggle thumbnails">
          Pages
        </button>
        <div className="flex items-center gap-1">
          <button type="button" className={btn} onClick={() => go(page - 1)} disabled={page <= 1} aria-label="Previous page">
            ‹
          </button>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const n = parseInt(pageInput, 10);
              if (Number.isFinite(n)) go(n);
              setTyped(null);
            }}
            className="flex items-center gap-1 text-sm text-muted"
          >
            <input
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value.replace(/\D/g, ""))}
              onBlur={() => setTyped(null)}
              inputMode="numeric"
              aria-label="Page number"
              className="w-12 rounded-lg border border-line px-1.5 py-1 text-center text-ink"
            />
            <span>/ {count || "…"}</span>
          </form>
          <button type="button" className={btn} onClick={() => go(page + 1)} disabled={!count || page >= count} aria-label="Next page">
            ›
          </button>
        </div>
        <div className="flex items-center gap-1">
          <button type="button" className={btn} onClick={() => changeZoom(effZoom.current / 1.25)} aria-label="Zoom out">
            −
          </button>
          <span className="w-12 text-center text-sm text-muted" data-testid="pr-zoom">
            {pct}%
          </span>
          <button type="button" className={btn} onClick={() => changeZoom(effZoom.current * 1.25)} aria-label="Zoom in">
            +
          </button>
          <button type="button" className={btn} onClick={() => changeZoom("width")} aria-pressed={mode === "width"}>
            {compact ? "Width" : "Fit width"}
          </button>
          {!compact && (
            <button type="button" className={btn} onClick={() => changeZoom("page")} aria-pressed={mode === "page"}>
              Fit page
            </button>
          )}
        </div>
        <form
          className={`ml-auto items-center gap-1 ${compact ? "hidden" : "flex"}`}
          onSubmit={(e) => {
            e.preventDefault();
            void findMatch(1);
          }}
          role="search"
        >
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setNotFound(false);
            }}
            placeholder="Search text"
            aria-label="Search in document"
            className="w-36 rounded-lg border border-line px-2 py-1.5 text-sm md:w-52"
          />
          <button type="button" className={btn} onClick={() => void findMatch(-1)} disabled={!q || searching} aria-label="Previous match page">
            ↑
          </button>
          <button type="submit" className={btn} disabled={!q || searching} aria-label="Next match page">
            ↓
          </button>
          <span className="min-w-14 text-xs text-muted" aria-live="polite">
            {searching ? "Searching…" : notFound ? "No matches" : q ? `${matches} here` : ""}
          </span>
        </form>
      </div>

      <div className="relative flex min-h-0 flex-1">
        {/* Thumbnail strip: sidebar on desktop, overlay drawer on mobile */}
        {thumbsOpen && count > 0 && (
          <aside className="absolute inset-y-0 left-0 z-10 w-28 border-r border-line bg-white shadow-lg md:relative md:inset-auto md:shrink-0 md:shadow-none">
            <Thumbnails
              documentId={documentId}
              count={count}
              page={page}
              onSelect={(n) => {
                go(n);
                if (!window.matchMedia(DESKTOP).matches) setThumbsOpen(false);
              }}
            />
          </aside>
        )}

        {/* Page viewport */}
        <div
          ref={viewport}
          tabIndex={0}
          className="min-w-0 flex-1 overflow-auto overscroll-contain bg-soft outline-none"
          style={{ touchAction: "pan-x pan-y", padding: PAD }}
          data-testid="pr-viewport"
        >
          {error && <p className="m-4 rounded-lg bg-white p-3 text-sm text-red-700">{error}</p>}
          <div className="mx-auto w-fit">
            <PageView
              key={pageKey}
              documentId={documentId}
              data={data}
              width={width}
              height={height}
              src={pageImageUrl(documentId, page, imgScale)}
              page={page}
              query={q}
              highlight={highlight}
              activeFigureId={active && active.page === page ? active.id : undefined}
              onFigure={openFigure}
              onReference={followReference}
            />
          </div>
        </div>
      </div>

      {modal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={modal.caption ?? "Figure"}
          onClick={() => setModal(null)}
          data-testid="pr-figure-modal"
        >
          <div className="max-h-full max-w-3xl overflow-auto rounded-2xl bg-white p-4" onClick={(e) => e.stopPropagation()}>
            {figUrl ? (
              // eslint-disable-next-line @next/next/no-img-element -- backend figure crop
              <img src={figUrl} alt={modal.caption ?? modal.id} className="mx-auto max-h-[70dvh] w-auto" />
            ) : (
              <p className="text-muted">No image for this figure.</p>
            )}
            {modal.caption && <p className="mt-3 text-sm font-semibold text-ink">{modal.caption}</p>}
            <div className="mt-3 text-right">
              <button type="button" className="btn btn-outline" onClick={() => setModal(null)} autoFocus>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
