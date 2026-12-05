"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { uploadDocument } from "@/lib/docs-api";
import { useT } from "@/i18n/useI18n";
import { log, logError } from "@/lib/log";

export default function UploadCard() {
  const t = useT();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [dragging, setDragging] = useState(false);

  async function send(file: File) {
    setProblem("");
    setBusy(t("upload.uploading", { name: file.name }));
    log("upload start", file.name, file.size);
    try {
      const doc = await uploadDocument(file);
      log("upload done", doc.id, `${doc.page_count} pages`, `${doc.sections.length} sections`);
      setBusy(t("upload.opening"));
      router.push(`/doc/${doc.id}`);
    } catch (e) {
      logError("upload failed", e);
      setProblem(e instanceof Error ? e.message : t("upload.failed"));
      setBusy(null);
    }
  }

  function pick(file?: File) {
    if (!file) return;
    if (!/\.(pdf|txt)$/i.test(file.name)) return setProblem(t("upload.onlyTypes"));
    void send(file);
  }

  async function useSample() {
    const blob = await (await fetch("/sample-lesson.txt")).blob();
    pick(new File([blob], "renewable_energy.txt", { type: "text/plain" }));
  }

  return (
    <section id="upload" aria-labelledby="upload-h" className="card flex h-full flex-col p-4">
      <h2 id="upload-h" className="text-lg font-bold">{t("upload.title")}</h2>
      <label
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); pick(e.dataTransfer.files[0]); }}
        className={`mt-3 block flex-1 cursor-pointer rounded-xl border-2 border-dashed border-brand p-4 text-center focus-within:ring-2 focus-within:ring-brand ${dragging ? "bg-line" : "bg-sky"}`}
      >
        <input type="file" accept=".pdf,.txt" disabled={busy !== null} className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
        <span className="block font-bold">{busy ?? t("upload.drop")}</span>
        <span className="mt-1 block text-sm">{t("upload.hint")}</span>
      </label>
      <button type="button" onClick={useSample} disabled={busy !== null} className="mt-2 text-sm font-bold text-brand underline disabled:opacity-50">
        {t("upload.sample")}
      </button>
      {problem && <p role="alert" className="mt-2 font-bold text-red-700">{problem} <span className="font-normal">{t("upload.retryHint")}</span></p>}
    </section>
  );
}
