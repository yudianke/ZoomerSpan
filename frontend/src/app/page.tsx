"use client";

import { useState } from "react";
import Header from "@/components/Header";
import { Faq, Features, Hero } from "@/components/Landing";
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
    window.scrollTo({ top: 0, behavior: "instant" });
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

  const alerts = (error || notice) && (
    <div className="wrap mt-4 space-y-3">
      {error && (
        <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 font-bold text-red-800">
          {error} <span className="block text-sm font-normal">You can try again.</span>
        </p>
      )}
      {notice && <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 font-bold">{notice}</p>}
    </div>
  );

  return (
    <>
      <Header reading={chapter !== null} onHome={restart} />
      <main>
        {chapter ? (
          <>
            {alerts}
            <div className="mx-auto my-6 max-w-2xl space-y-6 px-4">
              <Reader chapter={chapter} mastery={mastery} />
              <Quiz
                key={chapter.chapter_id}
                chapterId={chapter.chapter_id}
                quiz={chapter.quiz}
                result={result}
                busy={busy !== null}
                offline={offline}
                onSubmit={onSubmit}
                onContinue={() => result && show(result.next_chapter)}
              />
            </div>
          </>
        ) : (
          <>
            <Hero />
            <Features />
            {alerts}
            <Setup
              busy={busy}
              onGenerate={onGenerate}
              onOffline={() => { setError(""); setOffline(true); show(sample as Chapter); }}
            />
            <Faq />
          </>
        )}
      </main>
      <footer className="border-t border-line bg-soft py-6 text-sm text-muted">
        <p className="wrap">ZoomerSpan · Turn textbooks into adventures · Hackathon project for UN SDG 4</p>
      </footer>
    </>
  );
}
