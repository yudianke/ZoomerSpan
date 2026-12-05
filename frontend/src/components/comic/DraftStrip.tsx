"use client";

import { useT } from "@/i18n/useI18n";
import type { DraftPanel } from "@/lib/jobs";
import { panelUrl } from "@/lib/jobs";
import { stripsOf } from "@/lib/strips";

/**
 * The comic while it is still being drawn: text panels (scene and dialogue) in the same 4-koma strips as the
 * finished reader, so reading can start right after the story is written. Each picture replaces its scene text in place.
 */
export default function DraftStrip({ panels, images }: { panels: DraftPanel[]; images: Record<string, string> }) {
  const t = useT();
  const strips = stripsOf({ panels: panels.map((p) => ({ ...p, concept_ids: [] as string[] })) });
  return (
    <div className="mt-5 space-y-6 rounded-2xl bg-[#fbf7ee] p-4 text-ink" data-testid="draft-strips">
      <p className="text-sm font-bold">{t("draft.hint")}</p>
      {strips.map((strip, n) => (
        <section key={strip.id} aria-label={t("reader.stripTitle", { n: n + 1 })} className="mx-auto max-w-md">
          <h3 className="mb-2 flex items-center gap-2 font-bold"><span className="rounded bg-ink px-2 py-0.5 text-xs text-white">{n + 1}</span>{t("reader.stripTitle", { n: n + 1 })}</h3>
          <div className="flex flex-col gap-[3px] overflow-hidden border-[3px] border-[#14161f] bg-white shadow-[6px_6px_0_#14161f]">
            {strip.panels.map(({ panel }) => (
              <figure key={panel.id} className="relative aspect-4/3 overflow-hidden bg-white">
                {images[panel.id] ? (
                  // eslint-disable-next-line @next/next/no-img-element -- panel image straight from the backend media dir
                  <img src={panelUrl(images[panel.id])} alt={panel.alt_text} className="absolute inset-0 size-full object-cover" />
                ) : (
                  <div role="img" aria-label={panel.alt_text} className="absolute inset-0 flex items-start justify-center bg-linear-to-br from-sky to-line p-3 pt-6">
                    <p className="max-w-xs rounded-lg bg-white/90 px-3 py-1.5 text-center text-xs italic text-muted">{panel.scene}</p>
                  </div>
                )}
                <figcaption className="absolute inset-x-2 bottom-2 flex max-h-[68%] flex-col gap-1 overflow-y-auto">
                  {panel.dialogue.map((line, i) => (
                    <p key={i} className={`max-w-[88%] rounded-2xl border-2 border-[#14161f] bg-white px-3 py-1 text-[13px] leading-snug shadow-[2px_2px_0_#14161f] ${i % 2 ? "self-end" : "self-start"}`}>
                      <span className="block text-[10px] font-extrabold uppercase text-brand">{line.speaker}</span>
                      {line.text}
                    </p>
                  ))}
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
