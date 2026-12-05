"use client";

import { useEffect } from "react";

/**
 * Full-screen views (the comic reader) cover the site header visually; this also takes it out of the
 * tab order and the accessibility tree while mounted, so keyboard and screen reader focus stay inside the view.
 */
export function useInertChrome() {
  useEffect(() => {
    const els = [...document.querySelectorAll<HTMLElement>("body > header, body > aside, body > .a11y-skip")];
    els.forEach((el) => el.setAttribute("inert", ""));
    return () => els.forEach((el) => el.removeAttribute("inert"));
  }, []);
}
