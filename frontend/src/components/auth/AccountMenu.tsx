"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useT } from "@/i18n/useI18n";
import { getMe, logout, type Me } from "@/lib/api/auth";

/** Header entry for accounts. Renders nothing while loading, when the server runs without accounts, or when it is unreachable. */
export default function AccountMenu() {
  const t = useT();
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    let live = true;
    getMe().then((m) => live && setMe(m));
    return () => void (live = false);
  }, []);
  if (!me?.auth_enabled) return null;
  if (!me.user) return <Link href="/login" className="btn btn-outline max-sm:px-3">{t("auth.login")}</Link>;
  const email = me.user.email;
  const signOut = () =>
    logout().finally(() => {
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload on purpose: every list refetches as the account
      window.location.href = "/";
    });
  return (
    <details className="relative">
      <summary aria-label={t("auth.account")} title={email} className="flex size-10 list-none items-center justify-center rounded-full bg-sky font-extrabold text-brand uppercase">{email[0]}</summary>
      <div className="card absolute right-0 top-12 z-40 w-64 space-y-3 p-4 shadow-lg">
        <p className="truncate text-sm text-muted">{t("auth.signedInAs", { email })}</p>
        <button type="button" className="btn btn-outline w-full" onClick={signOut}>{t("auth.logout")}</button>
      </div>
    </details>
  );
}
