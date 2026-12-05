// Synthetic page content for the mock backend: SVG "page renders", text blocks and figures.
import type { PageData } from "../types";

const WORDS = "energy power watt joule solar wind turbine grid storage battery efficiency demand supply carbon heat load capacity voltage current inverter".split(" ");

function rng(seed: number) {
  let s = seed >>> 0 || 1;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 2 ** 32);
}

const sentence = (r: () => number, n: number) => {
  const w = Array.from({ length: n }, () => WORDS[Math.floor(r() * WORDS.length)]);
  return w.join(" ").replace(/^./, (c) => c.toUpperCase()) + ".";
};

export const chapterOf = (page: number, pagesPerChapter: number) => Math.floor((page - 1) / pagesPerChapter) + 1;
/** One figure on every page where page % 4 == 2, numbered "<chapter>.<n>". */
export const figureIdFor = (docId: string, page: number, ppc: number) =>
  page % 4 === 2 ? `${docId}-fig-${chapterOf(page, ppc)}-${page}` : null;
export const figureLabel = (id: string) => {
  const [, , ch, pg] = id.split("-");
  return `${ch}.${Number(pg) % 100}`;
};

export function mockPage(docId: string, page: number, heading: string, ppc: number): PageData {
  const r = rng(page * 7919 + docId.length);
  const fig = figureIdFor(docId, page, ppc);
  const blocks: PageData["blocks"] = [{ type: "heading", text: heading }];
  const references: PageData["references"] = [];
  const prevFig = page > 2 ? figureIdFor(docId, page - ((page - 2) % 4 || 4), ppc) : null;
  for (let i = 0; i < 3; i++) {
    let text = `${sentence(r, 14)} ${sentence(r, 18)} ${sentence(r, 11)}`;
    if (i === 1 && fig) {
      const label = `Figure ${figureLabel(fig)}`;
      text += ` As shown in ${label}, ${sentence(r, 9).toLowerCase()}`;
      references.push({ text: label, target_figure_id: fig });
    }
    if (i === 2 && prevFig && prevFig !== fig) {
      const label = `Figure ${figureLabel(prevFig)}`;
      text += ` Compare with ${label} on an earlier page.`;
      references.push({ text: label, target_figure_id: prevFig });
    }
    blocks.push({ type: "paragraph", text });
  }
  const figures: PageData["figures"] = [];
  if (fig) {
    const caption = `Figure ${figureLabel(fig)}: ${sentence(r, 7)}`;
    figures.push({ id: fig, caption, url: figureDataUrl(fig, caption) });
    blocks.push({ type: "caption", text: caption });
  }
  return { page, blocks, figures, references };
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const svgUrl = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;

export function figureDataUrl(id: string, caption: string) {
  const bars = Array.from({ length: 6 }, (_, i) => {
    const h = 30 + ((id.length * 37 + i * 53) % 110);
    return `<rect x="${40 + i * 50}" y="${170 - h}" width="34" height="${h}" fill="#0056d2" opacity="${0.4 + i * 0.1}"/>`;
  }).join("");
  return svgUrl(`<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220" viewBox="0 0 400 220"><rect width="400" height="220" fill="#f0f6ff"/><line x1="30" y1="170" x2="380" y2="170" stroke="#00255d"/>${bars}<text x="200" y="200" font-family="sans-serif" font-size="12" text-anchor="middle" fill="#00255d">${esc(caption.slice(0, 60))}</text></svg>`);
}

export function pageImageUrl(title: string, page: number, data: PageData) {
  const lines = data.blocks
    .map((b, i) => {
      const y = 120 + i * 110;
      if (b.type === "heading") return `<text x="60" y="${y}" font-family="Georgia,serif" font-size="26" font-weight="bold" fill="#0f1114">${esc(b.text.slice(0, 44))}</text>`;
      if (b.type === "caption") return `<text x="60" y="${y}" font-family="Georgia,serif" font-size="14" font-style="italic" fill="#5b6780">${esc(b.text.slice(0, 70))}</text>`;
      const bars = [0, 1, 2, 3].map((k) => `<rect x="60" y="${y - 20 + k * 18}" width="${k === 3 ? 260 : 480}" height="8" rx="3" fill="#c9d3e3"/>`).join("");
      return bars;
    })
    .join("");
  const fig = data.figures[0] ? `<rect x="60" y="${120 + data.blocks.length * 110}" width="480" height="140" fill="#f0f6ff" stroke="#0056d2"/><text x="300" y="${120 + data.blocks.length * 110 + 76}" text-anchor="middle" font-family="sans-serif" font-size="14" fill="#0056d2">${esc(data.figures[0].caption?.slice(0, 40) ?? "Figure")}</text>` : "";
  return svgUrl(`<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800" viewBox="0 0 600 800"><rect width="600" height="800" fill="white"/><text x="60" y="50" font-family="sans-serif" font-size="12" fill="#5b6780">${esc(title.slice(0, 60))}</text>${lines}${fig}<text x="300" y="770" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#5b6780">${page}</text></svg>`);
}
