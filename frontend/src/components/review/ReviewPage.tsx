"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { answerCard, fetchQueue, type Grade, type ReviewAnswer, type ReviewCard } from "@/lib/api/review";
import { log, logError } from "@/lib/log";
import FlipCard from "./FlipCard";
import GradeButtons from "./GradeButtons";
import ReviewSummary from "./ReviewSummary";
import { useReviewT } from "./strings";

const GRADE_KEYS: Record<string, Grade> = { "1": "again", "2": "hard", "3": "good", "4": "easy" };

export default function ReviewPage() {
  const t = useReviewT();
  const [cards, setCards] = useState<ReviewCard[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [answers, setAnswers] = useState<ReviewAnswer[]>([]);
  const [failed, setFailed] = useState(0);
  const pending = useRef(0);
  const [saving, setSaving] = useState(false);

  const fetchCards = useCallback(() => {
    fetchQueue()
      .then((q) => {
        log("review queue", q.due_count, "due");
        setCards(q.cards);
      })
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(fetchCards, [fetchCards]);
  const load = () => {
    setError(null);
    setCards(null);
    setIndex(0);
    setFlipped(false);
    setAnswers([]);
    setFailed(0);
    fetchCards();
  };

  const grade = useCallback((g: Grade) => {
    if (!cards || !flipped) return;
    const card = cards[index];
    // Optimistic: move on at once, save in the background (the settlement waits for the last save).
    setIndex((i) => i + 1);
    setFlipped(false);
    pending.current += 1;
    setSaving(true);
    answerCard(card.id, g)
      .then((a) => setAnswers((prev) => [...prev, a]))
      .catch((e) => {
        logError("review answer failed", card.id, e);
        setFailed((n) => n + 1);
      })
      .finally(() => {
        pending.current -= 1;
        if (pending.current === 0) setSaving(false);
      });
  }, [cards, flipped, index]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement | null)?.closest("input, textarea, select")) return;
      if (e.key === " " && cards && index < cards.length && !flipped) {
        e.preventDefault();
        setFlipped(true);
      } else if (GRADE_KEYS[e.key]) grade(GRADE_KEYS[e.key]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cards, index, flipped, grade]);

  const total = cards?.length ?? 0;
  const finished = cards !== null && index >= total;
  return (
    <div className="wrap max-w-2xl py-8">
      <h1 className="text-3xl font-extrabold">{t("title")}</h1>
      <p className="mt-1 text-muted">{t("intro")}</p>
      <div className="mt-6">
        {error && (
          <div role="alert" className="card p-6">
            <p className="font-bold text-red-700">{t("failed")}</p>
            <p className="mt-1 text-sm text-muted">{error}</p>
            <button type="button" className="btn btn-outline mt-4" onClick={load}>{t("retry")}</button>
          </div>
        )}
        {!error && cards === null && <p aria-busy="true" className="text-muted">{t("loading")}</p>}
        {!error && finished && total === 0 && (
          <div className="card p-8 text-center">
            <h2 className="text-2xl font-extrabold">{t("empty")}</h2>
            <p className="mt-2 text-muted">{t("emptyHint")}</p>
            <Link href="/" className="btn btn-primary mt-6">{t("toLibrary")}</Link>
          </div>
        )}
        {!error && finished && total > 0 && (saving ? <p aria-busy="true" className="text-muted">{t("saving")}</p> : <ReviewSummary answers={answers} failed={failed} onMore={load} />)}
        {!error && cards && !finished && (
          <>
            <div className="mb-3 flex items-center gap-3 text-sm font-bold text-muted">
              <progress className="h-2 flex-1 accent-brand" value={index} max={total} aria-label={t("progress", { i: index + 1, n: total })} />
              <span>{t("progress", { i: index + 1, n: total })}</span>
            </div>
            <FlipCard key={cards[index].id} card={cards[index]} flipped={flipped} onFlip={() => setFlipped(true)} />
            {flipped ? <GradeButtons onGrade={grade} /> : <p className="mt-3 text-center text-sm text-muted">{t("flipHint")}</p>}
          </>
        )}
      </div>
    </div>
  );
}
