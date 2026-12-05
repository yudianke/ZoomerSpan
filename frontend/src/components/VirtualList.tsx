"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";

type Props = {
  count: number;
  rowHeight: number;
  renderRow: (index: number) => React.ReactNode;
  /** Scroll this row into view when it changes. */
  scrollToIndex?: number;
  label: string;
  overscan?: number;
  className?: string;
};

/** Fixed-row-height windowing: only the visible rows are in the DOM, so thousands of rows stay cheap. */
export default function VirtualList({ count, rowHeight, renderRow, scrollToIndex, label, overscan = 6, className = "" }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState(0);
  const [height, setHeight] = useState(600);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setHeight(el.clientHeight);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useLayoutEffect(() => {
    const el = ref.current;
    if (el && scrollToIndex !== undefined && scrollToIndex >= 0) {
      const y = scrollToIndex * rowHeight;
      if (y < el.scrollTop || y + rowHeight > el.scrollTop + el.clientHeight) el.scrollTop = Math.max(0, y - el.clientHeight / 3);
    }
  }, [scrollToIndex, rowHeight]);

  const onScroll = useCallback(() => setTop(ref.current?.scrollTop ?? 0), []);
  const first = Math.max(0, Math.floor(top / rowHeight) - overscan);
  const last = Math.min(count, Math.ceil((top + height) / rowHeight) + overscan);
  const rows = [];
  for (let i = first; i < last; i++) {
    rows.push(
      <div key={i} style={{ position: "absolute", top: i * rowHeight, height: rowHeight, left: 0, right: 0 }}>
        {renderRow(i)}
      </div>,
    );
  }
  return (
    <div ref={ref} onScroll={onScroll} role="list" aria-label={label} className={`overflow-y-auto ${className}`}>
      <div style={{ height: count * rowHeight, position: "relative" }}>{rows}</div>
    </div>
  );
}
