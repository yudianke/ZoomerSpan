"use client";

import { Component, type ErrorInfo, type ReactNode } from "react";
import { useT } from "@/i18n/useI18n";
import { logError } from "@/lib/log";

function Fallback({ onRetry }: { onRetry: () => void }) {
  const t = useT();
  return (
    <div role="alert" className="card my-4 flex flex-wrap items-center gap-3 p-4 text-sm">
      <span className="font-bold">{t("boundary.section")}</span>
      <button type="button" className="btn btn-outline" onClick={onRetry}>{t("boundary.retry")}</button>
    </div>
  );
}

/** Local error boundary: a render error in one block shows "This section couldn't load" instead of the Next.js global error page. */
export default class SectionBoundary extends Component<{ name: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    logError(`section "${this.props.name}" crashed`, error, info.componentStack);
  }

  render() {
    return this.state.failed ? <Fallback onRetry={() => this.setState({ failed: false })} /> : this.props.children;
  }
}
