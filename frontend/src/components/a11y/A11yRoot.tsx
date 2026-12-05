"use client";

import { useEffect } from "react";
import "./a11y.css";
import { applySettings, getSettings, useAnnouncement } from "./settings";

/** Mount once in the root layout: loads the styles, applies saved settings and renders the polite live region. */
export default function A11yRoot() {
  const message = useAnnouncement();
  useEffect(() => {
    applySettings(getSettings());
    // Re-resolve "match my device" when the OS preference changes.
    const queries = ["(prefers-contrast: more)", "(prefers-reduced-motion: reduce)"].map((q) => window.matchMedia(q));
    const on = () => applySettings(getSettings());
    queries.forEach((q) => q.addEventListener("change", on));
    return () => queries.forEach((q) => q.removeEventListener("change", on));
  }, []);
  return <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">{message}</div>;
}
