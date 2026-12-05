"use client";

import { useT, useUiLang } from "./useI18n";

/** UI language toggle for the Header. */
export default function LangSwitch() {
  const [lang, setLang] = useUiLang();
  const t = useT();
  return (
    <button type="button" onClick={() => setLang(lang === "zh" ? "en" : "zh")} aria-label={t("lang.ui")} title={t("lang.ui")} className="rounded-full border border-line px-3 py-1 text-sm font-bold hover:bg-soft">
      {lang === "zh" ? "EN" : "中文"}
    </button>
  );
}
