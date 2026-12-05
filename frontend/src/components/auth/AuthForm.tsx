"use client";

import Link from "next/link";
import { useState } from "react";
import { useT } from "@/i18n/useI18n";
import { login, register } from "@/lib/api/auth";
import { log } from "@/lib/log";

/** One form for /login and /signup. On success the page reloads so every list and progress bar refetches as the account. */
export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const t = useT();
  const signup = mode === "signup";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await (signup ? register : login)(email, password);
      log(`${mode} ok, merged`, result.merged);
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload on purpose: every list refetches as the account
      window.location.href = "/";
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("auth.failed"));
      setBusy(false);
    }
  }

  return (
    <div className="wrap py-12">
      <form onSubmit={submit} className="card mx-auto max-w-md space-y-5 p-8">
        <div>
          <h1 className="text-3xl font-extrabold">{t(signup ? "auth.signupTitle" : "auth.loginTitle")}</h1>
          <p className="mt-2 text-muted">{t(signup ? "auth.signupIntro" : "auth.loginIntro")}</p>
        </div>
        <label className="block font-bold">
          {t("auth.email")}
          <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 block w-full rounded-lg border border-line px-3 py-2 font-normal" />
        </label>
        <label className="block font-bold">
          {t("auth.password")}
          <input type="password" required minLength={signup ? 8 : undefined} autoComplete={signup ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1 block w-full rounded-lg border border-line px-3 py-2 font-normal" />
          {signup && <span className="mt-1 block text-sm font-normal text-muted">{t("auth.passwordHint")}</span>}
        </label>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm font-bold text-red-800">{error}</p>}
        <button type="submit" disabled={busy} className="btn btn-primary w-full">{busy ? t("auth.working") : t(signup ? "auth.signup" : "auth.login")}</button>
        <p className="text-center text-sm text-muted">
          {t(signup ? "auth.haveAccount" : "auth.noAccount")}{" "}
          <Link href={signup ? "/login" : "/signup"} className="font-bold text-brand hover:underline">{t(signup ? "auth.login" : "auth.signup")}</Link>
        </p>
      </form>
    </div>
  );
}
