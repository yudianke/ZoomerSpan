import { PlayIcon } from "./icons";
import ProgressBar from "./ProgressBar";
import "./progress.css";

/** "Pick up where you left off" card. Pass href for a link or onContinue for a button. */
export default function ContinueLearning({ documentTitle, sectionTitle, moduleTitle, percent, done = false, href, onContinue }: {
  documentTitle: string; sectionTitle?: string | null; moduleTitle?: string; percent: number; done?: boolean; href?: string; onContinue?: () => void;
}) {
  const cta = done ? "Review" : percent > 0 ? "Continue" : "Start";
  const inner = <><PlayIcon size={14} /> {cta}</>;
  return (
    <section className="card zs-rise flex flex-col gap-4 bg-sky p-5 sm:flex-row sm:items-center" aria-label="Continue learning">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold uppercase tracking-wide text-muted">{done ? "Completed" : "Continue learning"}</p>
        <h3 className="truncate text-xl font-bold">{documentTitle}</h3>
        {sectionTitle && <p className="truncate text-muted">{moduleTitle ? `${moduleTitle} · ` : ""}{sectionTitle}</p>}
        <div className="mt-3 max-w-md"><ProgressBar percent={percent} showCount label="" /></div>
      </div>
      {href ? <a href={href} className="btn btn-primary inline-flex items-center justify-center gap-2">{inner}</a>
        : <button type="button" onClick={onContinue} className="btn btn-primary inline-flex items-center justify-center gap-2">{inner}</button>}
    </section>
  );
}
