"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import {
  ContinueLearning, LevelUp, ModeSelector, ModuleResult, ProgressBar, RewardLayer, SectionStatusBadge,
  StreakBadge, UnlockAnimation, XpToast, useProgress,
} from "@/components/progress";
import type { DocumentProgress, ModuleResultData, ProgressMode, ReportResult, SectionReport } from "@/lib/api/progress";

// Standalone playground. Default: offline simulation (no backend). ?doc=<document id>: real backend through useProgress.
const MODULES = [
  { id: "m1", title: "Module 1: Energy basics", lessons: [["s1", "What is energy?"], ["s2", "Sources of power"], ["s3", "Efficiency"]] },
  { id: "m2", title: "Module 2: Renewables", lessons: [["s4", "Solar"], ["s5", "Wind"], ["s6", "Storage"]] },
];
const LESSONS = MODULES.flatMap((m) => m.lessons.map(([id, title]) => ({ id, title, module: m.id })));
const TITLES = Object.fromEntries(LESSONS.map((l) => [l.id, l.title]));

function useMock() {
  const [mode, setMode] = useState<ProgressMode>("mandatory");
  const [chosen, setChosen] = useState(true);
  const [state, setState] = useState<Record<string, { read: number; passed: boolean; score: number | null; done: boolean }>>({});
  const [xp, setXp] = useState(120);
  const [lastResult, setLast] = useState<ReportResult | null>(null);

  const progress = useMemo<DocumentProgress>(() => {
    const done = (id: string) => state[id]?.done ?? false;
    const sections: DocumentProgress["sections"] = {};
    MODULES.forEach((m, mi) => m.lessons.forEach(([id], li) => {
      const s = state[id];
      let hint: string | null = null;
      if (mode === "mandatory" && !done(id)) {
        const prevMod = MODULES[mi - 1];
        if (prevMod && !prevMod.lessons.every(([x]) => done(x))) hint = `Complete "${prevMod.title}" first.`;
        else { const early = m.lessons.slice(0, li).find(([x]) => !done(x)); if (early) hint = `Finish "${early[1]}" and pass its quiz first.`; }
      }
      sections[id] = { status: done(id) ? "completed" : hint ? "locked" : s && s.read > 0 ? "in_progress" : "available",
        read_pct: s?.read ?? 0, quiz_passed: s?.passed ?? false, best_score: s?.score ?? null, unlock_hint: hint };
    }));
    const level = Math.floor((1 + Math.sqrt(1 + (4 * xp) / 50)) / 2);
    return {
      mode, mode_chosen: chosen, xp, level, xp_into_level: xp - 50 * level * (level - 1), xp_for_next: 100 * level, streak_days: 4,
      streak: { streak_days: 4, status: "at_risk", freezes: 1 },
      modules: MODULES.map((m) => ({ id: m.id, title: m.title, total: m.lessons.length, completed: m.lessons.filter(([x]) => done(x)).length })),
      sections, badges: [], overall: undefined,
    };
  }, [mode, chosen, state, xp]);

  const report = useCallback(async (sid: string, body: SectionReport): Promise<ReportResult | null> => {
    const prev = state[sid] ?? { read: 0, passed: false, score: null, done: false };
    const next = { ...prev, read: Math.max(prev.read, body.read_pct ?? 0), passed: prev.passed || !!body.quiz_passed, score: body.quiz_score ?? prev.score };
    next.done = prev.done || (next.read >= 90 && (next.passed || mode === "free"));
    const gain = (next.read >= 90 && prev.read < 90 ? 10 : 0) + (next.passed && !prev.passed ? 20 : 0);
    const merged = { ...state, [sid]: next };
    const before = progress.sections;
    setState(merged);
    setXp((x) => x + gain);
    const idx = LESSONS.findIndex((l) => l.id === sid);
    const unlocked = next.done && !prev.done && mode === "mandatory" && before[LESSONS[idx + 1]?.id]?.status === "locked" ? [LESSONS[idx + 1].id] : [];
    const mod = MODULES.find((m) => m.lessons.some(([x]) => x === sid))!;
    const clear = next.done && !prev.done && mod.lessons.every(([x]) => merged[x]?.done);
    const module_result: ModuleResultData | null = clear ? {
      module_id: mod.id, title: mod.title, score: 86, stars: 2, time_spent_sec: 412, xp_gained: 95 + 30, lessons: mod.lessons.length,
      concepts_total: 5, concepts_proficient: 3,
      concepts: [["Kinetic energy", "mastered"], ["Power", "proficient"], ["Efficiency", "proficient"], ["Heat loss", "familiar"], ["Joule", "attempted"]].map(([concept, level]) => ({ concept, level })) as ModuleResultData["concepts"],
    } : null;
    const result: ReportResult = { section: { ...progress.sections[sid], id: sid, completed: next.done }, unlocked, xp_gained: gain + (clear ? 30 : 0),
      xp_breakdown: [{ kind: "read", xp: next.read >= 90 && prev.read < 90 ? 10 : 0 }, { kind: "quiz_passed", xp: next.passed && !prev.passed ? 20 : 0 }, { kind: "module", xp: clear ? 30 : 0 }].filter((b) => b.xp),
      level_up: false, level: progress.level, xp: xp + gain, badges: [], module_result };
    setLast(result);
    return result;
  }, [state, mode, progress, xp]);

  return { progress, loading: false, error: null, setMode: async (m: ProgressMode) => { setMode(m); setChosen(true); }, report, lastResult, clearResult: () => setLast(null),
    reset: () => { setState({}); setXp(0); setChosen(false); setLast(null); } };
}

export default function Demo() {
  const doc = useSearchParams().get("doc");
  return doc ? <Live doc={doc} /> : <Offline />;
}

function Offline() {
  const mock = useMock();
  return <Playground p={mock} offline reset={mock.reset} />;
}

function Live({ doc }: { doc: string }) {
  return <Playground p={useProgress(doc)} offline={false} />;
}

type Api = ReturnType<typeof useMock> | ReturnType<typeof useProgress>;

function Playground({ p, offline, reset }: { p: Api; offline: boolean; reset?: () => void }) {
  const { progress, error, lastResult } = p;
  const [showLevel, setShowLevel] = useState(false);
  const [showUnlock, setShowUnlock] = useState(false);
  const [showXp, setShowXp] = useState(false);
  const [moduleResult, setModuleResult] = useState<ModuleResultData | null>(null);
  const [switching, setSwitching] = useState(false);

  const act = async (sid: string, body: SectionReport) => {
    const r = await p.report(sid, body);
    if (r?.module_result) setModuleResult(r.module_result);
  };

  if (error && !progress) return <main className="wrap py-10"><p role="alert" className="card border-red-300 bg-red-50 p-4">{error}</p></main>;
  if (!progress) return <main className="wrap py-10"><p className="text-muted">Loading progress…</p></main>;
  const live = !offline;
  const titles = live ? {} : TITLES;
  const overall = progress.overall ?? { completed: progress.modules.reduce((a, m) => a + m.completed, 0), total: progress.modules.reduce((a, m) => a + m.total, 0), percent: 0 };
  const percent = overall.total ? Math.round((100 * overall.completed) / overall.total) : 0;
  const current = progress.current_section_id ?? Object.entries(progress.sections).find(([, s]) => s.status === "available" || s.status === "in_progress")?.[0];
  const moduleOf = (sid: string) => progress.modules.find((m) => (live ? false : MODULES.find((mm) => mm.id === m.id)?.lessons.some(([x]) => x === sid)))?.title;

  return (
    <main className="wrap space-y-8 py-8">
      <header className="flex flex-wrap items-center gap-4">
        <div className="mr-auto">
          <h1 className="text-3xl font-extrabold">Progress components</h1>
          <p className="text-muted">{offline ? "Offline simulation. Add ?doc=<document id> to use the live backend." : `Live backend, document ${"" + (typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("doc") : "")}`}</p>
        </div>
        <span className="rounded-full bg-sky px-3 py-1 font-bold text-brand">Level {progress.level} · {progress.xp} XP</span>
        <StreakBadge days={progress.streak?.streak_days ?? progress.streak_days} status={progress.streak?.status} freezes={progress.streak?.freezes} />
        {reset && <button className="btn btn-outline" onClick={reset}>Reset demo</button>}
      </header>

      {!progress.mode_chosen || switching ? (
        <section className="card p-6">
          <h2 className="mb-4 text-2xl font-bold">{switching ? "Switch mode" : "How do you want to learn this one?"}</h2>
          <ModeSelector initial={progress.mode} switching={switching} confirmLabel={switching ? "Switch mode" : "Start reading"}
            onConfirm={async (m) => { await p.setMode(m); setSwitching(false); }} />
        </section>
      ) : (
        <>
          <ContinueLearning documentTitle="Renewable energy, chapter 1" sectionTitle={current ? titles[current] ?? current : null}
            moduleTitle={current ? moduleOf(current) : undefined} percent={percent} done={percent >= 100} onContinue={() => current && act(current, { read_pct: 50 })} />

          <section className="card space-y-5 p-6">
            <div className="flex flex-wrap items-center gap-3">
              <div className="mr-auto min-w-64 flex-1"><ProgressBar size="work" label="Whole work" percent={percent} completed={overall.completed} total={overall.total} /></div>
              <span className="text-sm text-muted">Mode: <strong>{progress.mode === "free" ? "Free" : "Quest"}</strong></span>
              <button className="btn btn-outline !py-1.5" onClick={() => setSwitching(true)}>Change mode</button>
            </div>
            {progress.modules.map((m) => (
              <div key={m.id} className="rounded-xl border border-line p-4">
                <ProgressBar label={m.title} completed={m.completed} total={m.total} />
                <ul className="mt-3 divide-y divide-line">
                  {Object.entries(progress.sections).filter(([sid]) => (live ? true : MODULES.find((mm) => mm.id === m.id)?.lessons.some(([x]) => x === sid))).map(([sid, s]) => (
                    <li key={sid} className="flex flex-wrap items-center gap-3 py-2">
                      <span className="min-w-40 flex-1 font-bold">{titles[sid] ?? sid}</span>
                      <span className="w-14 text-right text-sm tabular-nums text-muted">{Math.round(s.read_pct)}%</span>
                      <SectionStatusBadge status={s.status} hint={s.unlock_hint} />
                      <button className="btn btn-outline !px-3 !py-1 text-sm" disabled={s.status === "locked"} onClick={() => act(sid, { read_pct: 100, has_quiz: false })}>Read</button>
                      <button className="btn btn-primary !px-3 !py-1 text-sm" disabled={s.status === "locked"} onClick={() => act(sid, { read_pct: 100, quiz_score: 90, quiz_passed: true })}>Read + pass quiz</button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        </>
      )}

      <section className="card p-6">
        <h2 className="mb-3 text-2xl font-bold">Effects</h2>
        <div className="flex flex-wrap gap-3">
          <button className="btn btn-outline" onClick={() => setShowXp(true)}>XP toast</button>
          <button className="btn btn-outline" onClick={() => setShowUnlock(true)}>Unlock</button>
          <button className="btn btn-outline" onClick={() => setShowLevel(true)}>Level up</button>
          <button className="btn btn-outline" onClick={() => setModuleResult({ module_id: "m1", title: MODULES[0].title, score: 86, stars: 2, time_spent_sec: 412, xp_gained: 125, lessons: 3, concepts_total: 5, concepts_proficient: 3,
            concepts: [{ concept: "Kinetic energy", level: "mastered" }, { concept: "Power", level: "proficient" }, { concept: "Efficiency", level: "proficient" }, { concept: "Heat loss", level: "familiar" }, { concept: "Joule", level: "attempted" }] })}>Module result</button>
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-6 text-sm">
          {(["active", "at_risk", "freeze_ready", "restart"] as const).map((s) => <StreakBadge key={s} days={s === "restart" ? 0 : 7} status={s} freezes={1} showMessage />)}
        </div>
      </section>

      {moduleResult && <div className="fixed inset-0 z-40 overflow-auto bg-white/95 p-4 pt-12"><ModuleResult result={moduleResult} onReview={() => setModuleResult(null)} onContinue={() => setModuleResult(null)} /></div>}
      {showXp && <XpToast amount={35} breakdown={[{ kind: "read", xp: 10 }, { kind: "quiz_passed", xp: 20 }, { kind: "combo", xp: 5 }]} onDone={() => setShowXp(false)} />}
      {showUnlock && <UnlockAnimation sections={[{ id: "s2", title: "Sources of power" }]} onDone={() => setShowUnlock(false)} onOpen={() => setShowUnlock(false)} />}
      {showLevel && <LevelUp level={3} onClose={() => setShowLevel(false)} />}
      <RewardLayer result={lastResult} titles={titles} onClear={p.clearResult} />
    </main>
  );
}
