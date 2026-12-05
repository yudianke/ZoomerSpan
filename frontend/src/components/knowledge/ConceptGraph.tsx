"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  KNOWN_DOCUMENTS, RELATION_KINDS, isSampleData, getGraph, relationKind,
  type ConceptGraphData, type RelationKind,
} from "@/lib/api/knowledge";

const W = 1000;
const H = 640;

type Pos = { x: number; y: number };

/** Fruchterman-Reingold layout, run synchronously: a few hundred nodes finish in well under a second. */
function layout(data: ConceptGraphData): Map<string, Pos> {
  const t0 = performance.now();
  const n = data.nodes.length;
  const idx = new Map(data.nodes.map((nd, i) => [nd.id, i]));
  const xs = new Float64Array(n);
  const ys = new Float64Array(n);
  data.nodes.forEach((_, i) => {
    const a = i * 2.399963; // golden angle spiral for a stable start
    const r = 14 * Math.sqrt(i + 1) * (n > 100 ? 2.2 : 3.5);
    xs[i] = W / 2 + r * Math.cos(a);
    ys[i] = H / 2 + r * Math.sin(a);
  });
  const edges = data.edges
    .map((e) => [idx.get(e.source), idx.get(e.target)] as const)
    .filter((e): e is readonly [number, number] => e[0] != null && e[1] != null && e[0] !== e[1]);
  const area = W * H;
  const kk = Math.sqrt(area / Math.max(n, 1)) * 0.8;
  const dx = new Float64Array(n);
  const dy = new Float64Array(n);
  const iters = n > 400 ? 120 : 250;
  let temp = W / 8;
  for (let it = 0; it < iters; it++) {
    dx.fill(0);
    dy.fill(0);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let ex = xs[i] - xs[j];
        let ey = ys[i] - ys[j];
        let d2 = ex * ex + ey * ey;
        if (d2 < 0.01) {
          ex = Math.random() - 0.5;
          ey = Math.random() - 0.5;
          d2 = 0.01;
        }
        const f = (kk * kk) / d2;
        dx[i] += ex * f; dy[i] += ey * f;
        dx[j] -= ex * f; dy[j] -= ey * f;
      }
    }
    for (const [a, b] of edges) {
      const ex = xs[a] - xs[b];
      const ey = ys[a] - ys[b];
      const d = Math.sqrt(ex * ex + ey * ey) || 0.01;
      const f = d / kk;
      dx[a] -= ex * f; dy[a] -= ey * f;
      dx[b] += ex * f; dy[b] += ey * f;
    }
    for (let i = 0; i < n; i++) {
      dx[i] += (W / 2 - xs[i]) * 0.02; // gravity keeps components together
      dy[i] += (H / 2 - ys[i]) * 0.02;
      const d = Math.sqrt(dx[i] * dx[i] + dy[i] * dy[i]) || 0.01;
      const m = Math.min(d, temp);
      xs[i] += (dx[i] / d) * m;
      ys[i] += (dy[i] / d) * m;
    }
    temp *= 0.97;
  }
  console.info("[zs] graph layout", n, "nodes in", Math.round(performance.now() - t0), "ms");
  return new Map(data.nodes.map((nd, i) => [nd.id, { x: xs[i], y: ys[i] }]));
}

export default function ConceptGraph({ documentId }: { documentId: string }) {
  const router = useRouter();
  const focus = useSearchParams().get("focus");
  const [data, setData] = useState<ConceptGraphData | null>(null);
  const [error, setError] = useState("");
  const [hidden, setHidden] = useState<Set<RelationKind>>(new Set());
  const [hover, setHover] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const gRef = useRef<SVGGElement>(null);
  const view = useRef({ x: 0, y: 0, k: 1 });
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);

  useEffect(() => {
    let live = true;
    const t0 = performance.now();
    getGraph(documentId)
      .then((g) => {
        if (!live) return;
        console.info("[zs] graph loaded", documentId, g.nodes.length, "nodes", g.edges.length, "edges", Math.round(performance.now() - t0), "ms");
        setData(g);
      })
      .catch((e) => {
        console.error("[zs] graph failed", e);
        if (live) setError(e instanceof Error ? e.message : "Could not load the graph.");
      });
    return () => {
      live = false;
    };
  }, [documentId]);

  const pos = useMemo(() => {
    if (!data) return null;
    return layout(data);
  }, [data]);

  const maxW = useMemo(() => Math.max(1, ...(data?.nodes.map((n) => n.weight) ?? [1])), [data]);
  const minorCut = useMemo(() => {
    const ws = (data?.nodes.map((n) => n.weight) ?? []).sort((a, b) => b - a);
    return ws[Math.min(ws.length - 1, Math.max(0, Math.floor(ws.length * 0.15)))] ?? 0;
  }, [data]);
  const neighbors = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const e of data?.edges ?? []) {
      if (!m.has(e.source)) m.set(e.source, new Set());
      if (!m.has(e.target)) m.set(e.target, new Set());
      m.get(e.source)!.add(e.target);
      m.get(e.target)!.add(e.source);
    }
    return m;
  }, [data]);

  function apply() {
    const { x, y, k } = view.current;
    gRef.current?.setAttribute("transform", `translate(${x} ${y}) scale(${k})`);
    svgRef.current?.style.setProperty("--minor", k >= 1.6 ? "1" : "0");
  }

  // Wheel zoom around the cursor (needs a non-passive listener to stop page scroll).
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * W;
      const py = ((e.clientY - r.top) / r.height) * H;
      const v = view.current;
      const k = Math.min(8, Math.max(0.3, v.k * Math.exp(-e.deltaY * 0.0015)));
      v.x = px - ((px - v.x) / v.k) * k;
      v.y = py - ((py - v.y) / v.k) * k;
      v.k = k;
      apply();
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [data]);

  // Reset the camera on new data, or center on the focused concept.
  useEffect(() => {
    if (!pos) return;
    const f = focus ? pos.get(focus) : null;
    view.current = f ? { x: W / 2 - f.x * 2, y: H / 2 - f.y * 2, k: 2 } : { x: 0, y: 0, k: 1 };
    apply();
  }, [pos, focus]);

  function zoomBy(factor: number) {
    const v = view.current;
    const k = Math.min(8, Math.max(0.3, v.k * factor));
    v.x = W / 2 - ((W / 2 - v.x) / v.k) * k;
    v.y = H / 2 - ((H / 2 - v.y) / v.k) * k;
    v.k = k;
    apply();
  }

  const onPointerDown = (e: React.PointerEvent) => {
    drag.current = { x: e.clientX, y: e.clientY, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    const svg = svgRef.current;
    if (!d || !svg) return;
    const ddx = e.clientX - d.x;
    const ddy = e.clientY - d.y;
    if (!d.moved && Math.hypot(ddx, ddy) < 4) return;
    if (!d.moved) svg.setPointerCapture(e.pointerId);
    d.moved = true;
    const r = svg.getBoundingClientRect();
    view.current.x += (ddx / r.width) * W;
    view.current.y += (ddy / r.height) * H;
    d.x = e.clientX;
    d.y = e.clientY;
    apply();
  };
  const onPointerUp = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.moved) {
      justDragged.current = true;
      setTimeout(() => (justDragged.current = false), 0);
    }
  };
  const justDragged = useRef(false);

  function toggle(k: RelationKind) {
    setHidden((h) => {
      const n = new Set(h);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  }

  const hovNb = hover ? neighbors.get(hover) : null;
  const edgeVisible = (type: string) => !hidden.has(relationKind(type));

  return (
    <div>
      <div className="flex flex-wrap items-end gap-4">
        <div>
          <h1 className="text-3xl font-extrabold text-navy">Concept map</h1>
          <p className="mt-1 text-muted">Scroll to zoom, drag to pan, click a concept to open its wiki page.</p>
        </div>
        <select
          value={documentId}
          onChange={(e) => router.push(`/graph/${encodeURIComponent(e.target.value)}`)}
          aria-label="Document"
          className="ml-auto rounded-lg border border-line bg-white px-3 py-1.5"
        >
          {!KNOWN_DOCUMENTS.some((d) => d.id === documentId) && <option value={documentId}>{documentId}</option>}
          {KNOWN_DOCUMENTS.map((d) => (
            <option key={d.id} value={d.id}>{d.title}</option>
          ))}
        </select>
        {isSampleData() && <span className="rounded-full bg-soft px-2.5 py-1 text-xs text-muted">Sample data</span>}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Relationship types">
        {RELATION_KINDS.map((k) => (
          <button
            key={k.kind}
            type="button"
            aria-pressed={!hidden.has(k.kind)}
            onClick={() => toggle(k.kind)}
            className="flex items-center gap-1.5 rounded-full border border-line bg-white px-3 py-1 font-semibold hover:bg-sky"
            style={{ opacity: hidden.has(k.kind) ? 0.4 : 1 }}
          >
            <span className="inline-block h-1 w-5 rounded" style={{ background: k.color }} />
            {k.label}
          </button>
        ))}
        <span className="ml-auto flex overflow-hidden rounded-lg border border-line">
          <button type="button" aria-label="Zoom in" onClick={() => zoomBy(1.4)} className="bg-white px-3 py-1 text-lg font-bold text-brand hover:bg-sky">+</button>
          <button type="button" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.4)} className="border-l border-line bg-white px-3 py-1 text-lg font-bold text-brand hover:bg-sky">−</button>
          <button type="button" onClick={() => { view.current = { x: 0, y: 0, k: 1 }; apply(); }} className="border-l border-line bg-white px-3 py-1 font-semibold text-brand hover:bg-sky">Reset</button>
        </span>
      </div>

      <div className="card mt-3 overflow-hidden bg-soft">
        {error && <p className="p-6 text-red-700">{error}</p>}
        {!error && !data && <p className="p-6 text-muted" role="status">Loading concept map...</p>}
        {data && pos && (
          <svg
            ref={svgRef}
            viewBox={`0 0 ${W} ${H}`}
            className="h-[70vh] min-h-96 w-full touch-none select-none"
            style={{ ["--minor" as string]: "0" }}
            role="img"
            aria-label={`Concept map with ${data.nodes.length} concepts`}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          >
            <g ref={gRef}>
              <g strokeLinecap="round">
                {data.edges.map((e, i) => {
                  const a = pos.get(e.source);
                  const b = pos.get(e.target);
                  if (!a || !b || !edgeVisible(e.type)) return null;
                  const color = RELATION_KINDS.find((k) => k.kind === relationKind(e.type))!.color;
                  const lit = hover && (e.source === hover || e.target === hover);
                  return (
                    <line
                      key={i}
                      x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                      stroke={color}
                      strokeWidth={lit ? 3 : 1.4}
                      strokeOpacity={hover ? (lit ? 0.95 : 0.08) : 0.55}
                      vectorEffect="non-scaling-stroke"
                    />
                  );
                })}
              </g>
              <g>
                {data.nodes.map((nd) => {
                  const p = pos.get(nd.id)!;
                  const r = 5 + (nd.weight / maxW) * 9;
                  const dim = hover && hover !== nd.id && !hovNb?.has(nd.id);
                  const major = nd.weight >= minorCut || nd.id === focus || nd.id === hover || !!hovNb?.has(nd.id);
                  return (
                    <g
                      key={nd.id}
                      transform={`translate(${p.x} ${p.y})`}
                      opacity={dim ? 0.2 : 1}
                      onPointerEnter={() => setHover(nd.id)}
                      onPointerLeave={() => setHover(null)}
                      onClick={() => {
                        if (justDragged.current) return;
                        console.info("[zs] graph node click", nd.id);
                        router.push(`/wiki/${encodeURIComponent(nd.id)}`);
                      }}
                      className="cursor-pointer"
                    >
                      <circle r={r} fill={nd.id === focus ? "#d9480f" : "#0056d2"} stroke="white" strokeWidth={2} vectorEffect="non-scaling-stroke" />
                      <text
                        y={-r - 4}
                        textAnchor="middle"
                        fontSize={major ? 13 : 11}
                        fontWeight={major ? 700 : 500}
                        fill="#00255d"
                        stroke="white"
                        strokeWidth={3}
                        paintOrder="stroke"
                        style={major ? undefined : { opacity: "var(--minor)" }}
                        pointerEvents="none"
                      >
                        {nd.name}
                      </text>
                    </g>
                  );
                })}
              </g>
            </g>
          </svg>
        )}
      </div>
      {data && <p className="mt-2 text-sm text-muted">{data.nodes.length} concepts · {data.edges.length} relationships. <Link href="/search" className="text-brand hover:underline">Back to search</Link></p>}
    </div>
  );
}
