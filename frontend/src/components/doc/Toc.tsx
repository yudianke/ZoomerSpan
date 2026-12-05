"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import VirtualList from "@/components/VirtualList";
import { hasChildren, sectionForPage, visibleSections } from "@/lib/sections";
import type { DocumentDetail } from "@/lib/types";
import StatusDot from "./StatusDot";

type Props = {
  doc: DocumentDetail;
  mode: "original" | "comic";
  currentSectionId?: string;
  currentPage: number;
  onNavigate: () => void;
};

const ROW = 40;

export default function Sidebar(props: Props) {
  const [tab, setTab] = useState<"contents" | "pages">("contents");
  return (
    <div className="flex h-full flex-col">
      <div role="tablist" aria-label="Navigation" className="grid grid-cols-2 border-b border-line text-sm font-bold">
        {(["contents", "pages"] as const).map((t) => (
          <button key={t} role="tab" type="button" aria-selected={tab === t} onClick={() => setTab(t)} className={`py-2.5 capitalize ${tab === t ? "border-b-2 border-brand text-brand" : "text-muted hover:bg-soft"}`}>
            {t}
          </button>
        ))}
      </div>
      {tab === "contents" ? <Contents {...props} /> : <Pages {...props} />}
    </div>
  );
}

function Contents({ doc, mode, currentSectionId, currentPage, onNavigate }: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const sections = doc.sections;
  const rows = useMemo(() => visibleSections(sections, collapsed, query), [sections, collapsed, query]);
  const activeId = currentSectionId ?? sectionForPage(sections, currentPage)?.id;
  const activeRow = rows.findIndex((i) => sections[i].id === activeId);
  const ready = sections.filter((s) => s.status === "ready").length;

  function toggle(id: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  return (
    <>
      <div className="p-3">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={`Filter ${sections.length} sections`}
          aria-label="Filter sections by title"
          className="w-full rounded-lg border border-line px-3 py-2"
        />
        <p className="mt-1 text-xs text-muted">{ready} of {sections.length} sections generated</p>
      </div>
      {rows.length === 0 && <p className="px-4 text-sm text-muted">No section matches “{query}”.</p>}
      <VirtualList
        label="Table of contents"
        className="min-h-0 flex-1"
        count={rows.length}
        rowHeight={ROW}
        scrollToIndex={activeRow}
        renderRow={(r) => {
          const i = rows[r];
          const s = sections[i];
          const parent = !query && hasChildren(sections, i);
          const href = mode === "comic" ? `/doc/${doc.id}/section/${s.id}` : `/doc/${doc.id}/read?page=${s.page_start}`;
          return (
            <div role="listitem" aria-current={s.id === activeId ? "true" : undefined} className={`flex h-full items-center gap-1 pr-2 ${s.id === activeId ? "bg-sky font-bold" : "hover:bg-soft"}`} style={{ paddingLeft: query ? 8 : 8 + (s.level - 1) * 14 }}>
              {parent ? (
                <button type="button" aria-label={`${collapsed.has(s.id) ? "Expand" : "Collapse"} ${s.title}`} aria-expanded={!collapsed.has(s.id)} onClick={() => toggle(s.id)} className="w-5 shrink-0 text-muted">
                  {collapsed.has(s.id) ? "▸" : "▾"}
                </button>
              ) : (
                <span className="w-5 shrink-0" />
              )}
              <Link href={href} onClick={onNavigate} title={`${s.title} (pp. ${s.page_start}–${s.page_end})`} className="min-w-0 flex-1 truncate text-sm">
                {s.title}
              </Link>
              <span className="shrink-0 text-xs text-muted">p.{s.page_start}</span>
              <Link href={`/doc/${doc.id}/section/${s.id}`} onClick={onNavigate} aria-label={`Comic for ${s.title}: ${s.status ?? "none"}`} className="shrink-0 rounded px-1.5 py-1 hover:bg-white">
                <StatusDot status={s.status} />
              </Link>
            </div>
          );
        }}
      />
    </>
  );
}

function Pages({ doc, currentPage, onNavigate }: Props) {
  return (
    <VirtualList
      label="Pages"
      className="min-h-0 flex-1"
      count={doc.page_count}
      rowHeight={36}
      scrollToIndex={currentPage - 1}
      renderRow={(i) => {
        const n = i + 1;
        const sec = sectionForPage(doc.sections, n);
        return (
          <Link role="listitem" href={`/doc/${doc.id}/read?page=${n}`} onClick={onNavigate} aria-current={n === currentPage ? "page" : undefined} className={`flex h-full items-center gap-3 px-4 text-sm ${n === currentPage ? "bg-sky font-bold" : "hover:bg-soft"}`}>
            <span className="w-10 shrink-0 tabular-nums">{n}</span>
            <span className="truncate text-muted">{sec?.title}</span>
          </Link>
        );
      }}
    />
  );
}
