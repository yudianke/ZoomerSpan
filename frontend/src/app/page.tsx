"use client";

import { useState } from "react";
import Quiz from "@/components/Quiz";
import Reader from "@/components/Reader";
import Setup from "@/components/Setup";
import { answer, generate, upload } from "@/lib/api";
import sample from "@/lib/sample-chapter.json";
import type { AnswerResponse, Chapter, Mastery } from "@/lib/types";

export default function Home() {
  const [chapter, setChapter] = useState<Chapter | null>(null);
  const [offline, setOffline] = useState(false);
  const [result, setResult] = useState<AnswerResponse | null>(null);
  const [mastery, setMastery] = useState<Mastery>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function run(task: () => Promise<void>) {
    setError("");
    try {
      await task();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(null);
    }
  }

  function show(next: Chapter | null) {
    setChapter(next);
    setResult(null);
    window.scrollTo({ top: 0 });
  }

  const onGenerate = (file: File, genre: string, difficulty: string) =>
    run(async () => {
      setBusy("Reading your chapter…");
      const doc = await upload(file);
      setNotice(doc.truncated ? `Only the first five of ${doc.page_count} pages will be used.` : "");
      setBusy("Writing, checking and drawing your story…");
      const next = await generate(doc.document_id, genre, difficulty);
      setOffline(false);
      setMastery({});
      show(next);
    });

  const onSubmit = (index: number) =>
    run(async () => {
      if (!chapter) return;
      setBusy("answer");
      const response = await answer(chapter.chapter_id, chapter.quiz.id, index);
      setResult(response);
      setMastery(response.mastery);
    });

  function restart() {
    setError("");
    setNotice("");
    setMastery({});
    setOffline(false);
    show(null);
  }

  return (
    <main className="mx-auto w-full max-w-2xl space-y-6 px-4 py-6">
      <nav className="flex items-center justify-between">
        <button type="button" onClick={restart} className="display text-2xl">ZoomerSpan</button>
        {chapter && <button type="button" onClick={restart} className="btn bg-white text-sm">New story</button>}
      </nav>

      {error && (
        <p role="alert" className="ink-box bg-punch p-4 font-bold text-white">
          {error} <span className="block text-sm font-normal">You can try again.</span>
        </p>
      )}
      {notice && <p className="ink-box bg-sun p-3 font-bold">{notice}</p>}

      {chapter ? (
        <>
          <Reader chapter={chapter} mastery={mastery} />
          <Quiz
            key={chapter.chapter_id}
            quiz={chapter.quiz}
            result={result}
            busy={busy !== null}
            offline={offline}
            onSubmit={onSubmit}
            onContinue={() => result && show(result.next_chapter)}
          />
        </>
      ) : (
        <>
          <header className="halftone ink-box p-6 sm:p-10">
            <h1 className="display bg-white p-3 text-5xl sm:text-6xl">Turn textbooks into adventures.</h1>
            <p className="mt-4 border-3 border-ink bg-white p-3 text-lg">
              Upload a chapter and read it as a manhwa where the concepts drive the plot, then answer a question that
              shapes what happens next. Built for <strong>UN SDG 4: Quality Education</strong>.
            </p>
            <a href="#start" className="btn mt-4 inline-block bg-punch text-white">Start Learning</a>
          </header>
          <Setup
            busy={busy}
            onGenerate={onGenerate}
            onOffline={() => { setError(""); setOffline(true); show(sample as Chapter); }}
          />
        </>
      )}
    </main>
  );
}
