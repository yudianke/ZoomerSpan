"use client";

import { useState } from "react";

const MAX_BYTES = 5 * 1024 * 1024;
const GENRES = ["fantasy", "sci-fi", "mystery", "adventure"];
const LEVELS = ["beginner", "intermediate", "advanced"];

type Props = {
  busy: string | null;
  onGenerate: (file: File, genre: string, difficulty: string) => void;
  onOffline: () => void;
};

export default function Setup({ busy, onGenerate, onOffline }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [genre, setGenre] = useState("fantasy");
  const [difficulty, setDifficulty] = useState("beginner");
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState("");

  function pick(next?: File) {
    if (!next) return;
    if (!/\.(pdf|txt)$/i.test(next.name)) return setProblem("Only PDF or TXT files are supported.");
    if (next.size > MAX_BYTES) return setProblem("File is larger than 5 MiB.");
    setProblem("");
    setFile(next);
  }

  async function useSample() {
    const text = await (await fetch("/sample-lesson.txt")).blob();
    pick(new File([text], "renewable_energy.txt", { type: "text/plain" }));
    setGenre("fantasy");
    setDifficulty("beginner");
  }

  return (
    <section id="start" className="wrap mt-12">
      <h2 className="text-3xl font-bold">Create your story</h2>
      <div className="card mt-5 p-6 sm:p-8">

      <label
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); pick(e.dataTransfer.files[0]); }}
        className={`block cursor-pointer rounded-xl border-2 border-dashed border-brand p-8 text-center focus-within:ring-2 focus-within:ring-brand ${dragging ? "bg-line" : "bg-sky"}`}
      >
        <input type="file" accept=".pdf,.txt" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
        <span className="block text-lg font-bold">{file ? file.name : "Drop a chapter here, or click to choose"}</span>
        <span className="mt-1 block text-sm">PDF or TXT, up to 5 MiB. Only the first five PDF pages are used.</span>
      </label>
      <button type="button" onClick={useSample} className="mt-2 text-sm font-bold text-brand underline">
        No file? Use the sample lesson (Renewable Energy)
      </button>
      {problem && <p role="alert" className="mt-2 font-bold text-red-700">{problem}</p>}

      <Choice label="Genre" options={GENRES} value={genre} onChange={setGenre} />
      <Choice label="Difficulty" options={LEVELS} value={difficulty} onChange={setDifficulty} />

      <button
        type="button"
        disabled={!file || busy !== null}
        onClick={() => file && onGenerate(file, genre, difficulty)}
        className="btn btn-primary mt-6 w-full text-lg"
      >
        {busy ?? "Generate My Story"}
      </button>
      <button type="button" onClick={onOffline} className="mt-3 block text-sm text-muted underline">
        Backend offline? Read a bundled sample chapter
      </button>
      </div>
    </section>
  );
}

function Choice({ label, options, value, onChange }: { label: string; options: string[]; value: string; onChange: (v: string) => void }) {
  return (
    <fieldset className="mt-5">
      <legend className="font-bold">{label}</legend>
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={value === option}
            onClick={() => onChange(option)}
            className={`rounded-full border px-4 py-1.5 font-bold capitalize ${value === option ? "border-ink bg-ink text-white" : "border-line bg-white hover:bg-soft"}`}
          >
            {option}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
