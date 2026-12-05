"use client";

import Link from "next/link";
import { ReadingSettings } from "./a11y";
import { useT } from "@/i18n/useI18n";
import AccountMenu from "./auth/AccountMenu";
import ModeBadge from "./ModeBadge";
import ReviewNavLink from "./review/ReviewNavLink";

export default function Header() {
  const t = useT();
  return (
    <>
      <aside aria-label="Mission" className="bg-ink text-sm text-white">
        <p className="wrap py-2">{t("site.sdg")}</p>
      </aside>
      <header className="sticky top-0 z-30 border-b border-line bg-white">
        <div className="wrap flex h-18 items-center gap-3 sm:gap-6">
          <Link href="/" className="text-2xl text-brand">
            <strong className="font-extrabold">zoomerspan</strong> <span className="font-light max-sm:hidden">{t("site.tagline")}</span>
          </Link>
          <nav aria-label={t("nav.main")} className="flex gap-3 text-muted sm:gap-5">
            <Link href="/" className="font-bold hover:text-brand">{t("nav.library")}</Link>
            <Link href="/search" className="font-bold hover:text-brand">{t("nav.search")}</Link>
            <ReviewNavLink />
            <Link href="/settings" className="font-bold hover:text-brand">{t("nav.settings")}</Link>
          </nav>
          <div className="ml-auto flex items-center gap-2 sm:gap-3">
            <ModeBadge />
            <ReadingSettings />
            <Link href="/library#upload" className="btn btn-primary max-sm:px-3" aria-label={t("nav.upload")}>
              <svg aria-hidden viewBox="0 0 20 20" className="hidden size-5 max-sm:block" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M10 14V4m0 0L6 8m4-4 4 4M4 16h12" /></svg>
              <span className="max-sm:hidden">{t("nav.upload")}</span>
            </Link>
            <AccountMenu />
          </div>
        </div>
      </header>
    </>
  );
}
