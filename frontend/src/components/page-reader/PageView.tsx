"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { locate, toFractionBox, type BBox, type PageData, type PageFigure } from "@/lib/api/pages";
import { matchBlocks } from "./match";
import type { PageHighlight } from "./types";

type Props = {
  documentId: string;
  data: PageData | undefined;
  width: number;
  height: number;
  src: string;
  page: number;
  query: string;
  highlight?: PageHighlight;
  activeFigureId?: string;
  onFigure: (f: PageFigure) => void;
  onReference: (figureId: string) => void;
};

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

type Seg = { text: string; ref?: string; mark?: boolean };

/** Split block text into plain / reference / search-match segments. */
function segments(text: string, refs: { text: string; target_figure_id: string }[], query: string): Seg[] {
  let segs: Seg[] = [{ text }];
  if (refs.length) {
    const re = new RegExp(`(${refs.map((r) => esc(r.text)).join("|")})`, "g");
    segs = text.split(re).filter(Boolean).map((t) => {
      const r = refs.find((x) => x.text === t);
      return r ? { text: t, ref: r.target_figure_id } : { text: t };
    });
  }
  if (!query) return segs;
  const qre = new RegExp(`(${esc(query)})`, "gi");
  return segs.flatMap((s) =>
    s.text.split(qre).filter(Boolean).map((t) => ({ ...s, text: t, mark: t.toLowerCase() === query.toLowerCase() })),
  );
}

const pct = (b: BBox) => ({
  left: `${b[0] * 100}%`,
  top: `${b[1] * 100}%`,
  width: `${(b[2] - b[0]) * 100}%`,
  height: `${(b[3] - b[1]) * 100}%`,
});

export default function PageView({ documentId, data, width, height, src, page, query, highlight, activeFigureId, onFigure, onReference }: Props) {
  const [loaded, setLoaded] = useState(false);
  const [shownSrc, setShownSrc] = useState<string | null>(null);
  const focusRef = useRef<HTMLDivElement>(null);
  const textRef = useRef<HTMLDivElement>(null);

  // Swap in a new (sharper) image only once it has loaded, so zooming never flashes blank.
  useEffect(() => {
    let alive = true;
    const im = new Image();
    im.onload = () => {
      if (!alive) return;
      setShownSrc(src);
      setLoaded(true);
    };
    im.onerror = () => console.warn("[zs] page-reader image failed", src);
    im.src = src;
    return () => {
      alive = false;
    };
  }, [src]);

  const blocks = useMemo(
    () => (data?.blocks ?? []).map((b) => ({ ...b, box: toFractionBox(b.bbox, data) })),
    [data],
  );
  const figures = useMemo(
    () => (data?.figures ?? []).map((f) => ({ ...f, box: toFractionBox(f.bbox, data) })),
    [data],
  );

  // Highlight boxes: backend bboxes first; otherwise fuzzy-match the quote against the text layer, and
  // upgrade to the backend's /locate answer if it arrives.
  const forThisPage = !!highlight && (!highlight.page || highlight.page === page);
  const quote = forThisPage ? (highlight?.quote ?? highlight?.text ?? "") : "";
  const given = useMemo<BBox[]>(() => {
    if (!forThisPage || !highlight) return [];
    const raw = [...(highlight.bboxes ?? []), ...(highlight.bbox ? [highlight.bbox] : [])];
    return raw.map((b) => toFractionBox(b, data));
  }, [forThisPage, highlight, data]);
  const [located, setLocated] = useState<{ key: string; boxes: BBox[] } | null>(null);
  const locKey = `${documentId}:${page}:${quote}`;
  useEffect(() => {
    if (!quote || given.length) return;
    let alive = true;
    locate(documentId, page, quote).then((boxes) => {
      if (alive && boxes) setLocated({ key: locKey, boxes });
    });
    return () => {
      alive = false;
    };
  }, [documentId, page, quote, given.length, locKey]);
  const hlBoxes = useMemo<BBox[]>(() => {
    if (given.length) return given;
    if (located?.key === locKey) return located.boxes.map((b) => toFractionBox(b, data));
    if (!quote) return [];
    return matchBlocks(data?.blocks ?? [], quote).map((i) => blocks[i].box);
  }, [given, located, locKey, quote, data, blocks]);

  // Highlight stays strong for a few seconds, then fades out.
  const sig = `${page}:${hlBoxes.map((b) => b.join(",")).join("|")}`;
  const [fadedSig, setFadedSig] = useState("");
  useEffect(() => {
    if (!hlBoxes.length) return;
    const t = setTimeout(() => setFadedSig(sig), 5000);
    return () => clearTimeout(t);
  }, [sig, hlBoxes.length]);
  const faded = fadedSig === sig;

  const focusBox: BBox | undefined = useMemo(() => {
    const fig = figures.find((f) => f.id === activeFigureId);
    return fig?.box ?? hlBoxes[0];
  }, [figures, activeFigureId, hlBoxes]);

  // Fit each block's invisible text to its bbox so selection and link hit-areas line up with the image.
  useEffect(() => {
    const layer = textRef.current;
    if (!layer) return;
    layer.querySelectorAll<HTMLElement>("[data-block]").forEach((el) => {
      let lo = 3;
      let hi = Math.max(4, el.clientHeight);
      for (let i = 0; i < 9; i++) {
        const mid = (lo + hi) / 2;
        el.style.fontSize = `${mid}px`;
        if (el.scrollHeight <= el.clientHeight + 1) lo = mid;
        else hi = mid;
      }
      el.style.fontSize = `${lo}px`;
    });
  }, [blocks, width, height, query]);

  useEffect(() => {
    if (!query) return;
    textRef.current?.querySelector("[data-testid=pr-mark]")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [query, blocks]);

  useEffect(() => {
    if (!focusBox || !loaded) return;
    focusRef.current?.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
    console.info(`[zs] page-reader focus box on page ${page}`, focusBox);
  }, [focusBox, loaded, page, width]);

  return (
    <div
      className="relative select-none bg-white shadow-md ring-1 ring-line"
      style={{ width, height }}
      data-page={page}
      data-testid="pr-page"
    >
      {!loaded && <div className="absolute inset-0 animate-pulse bg-soft" aria-hidden />}
      {shownSrc && (
        // eslint-disable-next-line @next/next/no-img-element -- dynamic backend PNG, sized by the reader
        <img src={shownSrc} alt={`Page ${page}`} draggable={false} className="absolute inset-0 h-full w-full" />
      )}

      {hlBoxes.map((b, i) => (
        <div key={i} className={`pointer-events-none absolute rounded-sm bg-yellow-300/40 ring-2 ring-yellow-500/70 transition-opacity duration-1000 ${faded ? "opacity-0" : "opacity-100"}`}
          style={pct(b)} data-testid="pr-highlight" />
      ))}

      {focusBox && <div ref={focusRef} className="pointer-events-none absolute" style={pct(focusBox)} aria-hidden />}

      {/* Transparent text layer: selectable, copyable, searchable. */}
      <div ref={textRef} className="absolute inset-0 select-text" data-testid="pr-textlayer">
        {blocks.map((b, i) => {
          const w = (b.box[2] - b.box[0]) * width;
          const h = (b.box[3] - b.box[1]) * height;
          const fs = Math.max(4, Math.min(h, Math.sqrt((w * h) / (0.625 * Math.max(b.text.length, 1)))));
          const hit = !!query && b.text.toLowerCase().includes(query.toLowerCase());
          const refs = (data?.references ?? []).filter((r) => r.target_figure_id && b.text.includes(r.text)) as { text: string; target_figure_id: string }[];
          return (
            <div
              key={i}
              className={`absolute overflow-hidden rounded-sm text-transparent selection:bg-brand/30 selection:text-transparent ${hit ? "bg-orange-400/25 ring-2 ring-orange-500/60" : ""}`}
              style={{ ...pct(b.box), fontSize: fs, lineHeight: 1.4, textAlign: "justify", fontFamily: "Helvetica, Arial, sans-serif" }}
              data-block={b.type}
            >
              {segments(b.text, refs, query).map((s, j) =>
                s.ref ? (
                  <a
                    key={j}
                    href={`#${s.ref}`}
                    className="cursor-pointer rounded-sm bg-brand/10 text-transparent underline decoration-brand decoration-2 hover:bg-brand/25"
                    title={`Go to ${s.text}`}
                    data-ref={s.ref}
                    onClick={(e) => {
                      e.preventDefault();
                      onReference(s.ref!);
                    }}
                  >
                    {s.text}
                  </a>
                ) : s.mark ? (
                  <mark key={j} className="bg-transparent text-transparent" data-testid="pr-mark">
                    {s.text}
                  </mark>
                ) : (
                  <span key={j}>{s.text}</span>
                ),
              )}
            </div>
          );
        })}
      </div>

      {/* Figure hotspots */}
      {figures.map((f) => (
        <button
          key={f.id}
          type="button"
          aria-label={f.caption ? `Open ${f.caption}` : `Open figure ${f.id}`}
          title={f.caption ?? f.id}
          onClick={() => onFigure(f)}
          className={`absolute rounded-md border-2 transition-colors hover:bg-brand/15 focus-visible:outline-2 focus-visible:outline-brand ${
            f.id === activeFigureId ? "animate-pulse border-brand bg-brand/20" : "border-transparent hover:border-brand"
          }`}
          style={pct(f.box)}
          data-figure={f.id}
        />
      ))}
    </div>
  );
}
