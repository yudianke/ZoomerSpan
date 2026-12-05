"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { fetchReviewStats, REVIEW_CHANGED } from "@/lib/api/review";
import { log } from "@/lib/log";
import { useReviewT } from "./strings";

/** Header entry for /review with a red dot showing how many cards are due. Fails quietly: no dot when the backend is away. */
export default function ReviewNavLink() {
  const t = useReviewT();
  const [due, setDue] = useState(0);

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetchReviewStats()
        .then((s) => alive && setDue(s.due_count))
        .catch(() => alive && setDue(0));
    void load();
    window.addEventListener(REVIEW_CHANGED, load);
    window.addEventListener("focus", load);
    const timer = window.setInterval(load, 30000); // the header outlives page changes, so poll for newly due cards
    log("review badge polling started");
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", load);
      window.removeEventListener(REVIEW_CHANGED, load);
    };
  }, []);

  return (
    <Link href="/review" className="relative font-bold hover:text-brand" aria-label={due ? t("navDue", { n: due }) : t("nav")}>
      {t("nav")}
      {due > 0 && (
        <span aria-hidden className="absolute -right-4 -top-2 min-w-5 rounded-full bg-red-600 px-1.5 text-center text-xs font-bold leading-5 text-white">
          {due > 99 ? "99+" : due}
        </span>
      )}
    </Link>
  );
}
