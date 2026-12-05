"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { motion } from "framer-motion";
import { ArrowUpRight, BarChart3, BookOpen, Bookmark, Check, ChevronLeft, ChevronRight,
  CircleHelp, FileText, Layers3, Maximize, Plus, Sparkles, UploadCloud, Volume2, Zap } from "lucide-react";
import katex from "katex";
import { Slot } from "@radix-ui/react-slot";
import { cn } from "./utils";

const API = process.env.NEXT_PUBLIC_ZOOMER_API ?? "http://localhost:8000";
type Chapter = { title: string; start: number; end: number };
type Doc = { id: string; name: string; sample: boolean; chapters: Chapter[] };
type Preferences = { genre: string; style: string; level: string; depth: string; language: string; panels: number; accessibility: string };
type Attempt = { score: number; total: number; missed: string[] };
type Learning = { panel: number; furthest: number; bookmark: number | null; attempts: Attempt[] };
type Panel = { number: number; alt: string; dialogue: string[]; narration: string; formula_latex: string; diagram: string; pages: number[]; concept_ids: string[] };
type Concept = { id: string; name: string; objective: string; definition: string; example: string; formula_latex: string; misconception: string; pages: number[] };
type Question = { kind: string; prompt: string; options: string[]; pages: number[] };
type Story = { credit?: {label: string; url: string; note: string; adaptable_edition?: string; excerpts?: Record<string,string>}; knowledge: { concepts: Concept[] }; storyboard: { synopsis: string; panels: Panel[]; summary: string[]; flashcards: {front: string; back: string}[]; quiz: Question[] } };
type Job = { id: string; stage: string; progress: number; error: string | null };
type Episode = Job & { title: string; source: string; sample: boolean; offline_demo: boolean; document_id: string; chapter: number; predecessor: string | null; preferences: Preferences; learning: Learning; payload?: Story };
type Result = Attempt & {feedback: {correct: boolean; answer: number; explanation: string}[]};
type Page = "studio" | "upload" | "customize" | "generation" | "reader" | "quiz" | "library" | "analytics" | "about";
const initial: Preferences = { genre: "Fantasy", style: "Colored manhwa", level: "Beginner", depth: "Standard", language: "English", panels: 8, accessibility: "Standard" };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, init).catch(() => {
    throw new Error("The studio could not reach the local backend. Start ZoomerSpan’s FastAPI server on port 8000 and retry. The offline demo does not need API credits.");
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "The server could not complete the request.");
  }
  return response.json();
}
const json = (body: unknown, method = "POST") => ({method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
const asset = (id: string, name: string) => `${API}/episodes/${id}/assets/${name}`;

function Button({children, secondary, ...props}: React.ButtonHTMLAttributes<HTMLButtonElement> & {secondary?: boolean}) {
  return <button {...props} className={cn("button", secondary && "secondary", props.className)}>{children}</button>;
}
function LinkButton({children}: {children: ReactNode}) {
  return <Slot className="button secondary">{children}</Slot>;
}
function Formula({value}: {value: string}) {
  if (!value) return null;
  return <div className="formula" dangerouslySetInnerHTML={{__html: katex.renderToString(value, {throwOnError: false, trust: false, displayMode: true})}} />;
}

function CitationDialog({episode, selected, dialog}: {
  episode: Episode;
  selected?: Panel;
  dialog: React.RefObject<HTMLDialogElement | null>;
}) {
  const [source, setSource] = useState<{page: number; text: string}>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState<number>();
  const request = useRef(0);
  const credit = episode.payload?.credit;
  const concepts = episode.payload?.knowledge.concepts.filter((concept) => selected?.concept_ids.includes(concept.id)) ?? [];
  const pages = [...new Set([...(selected?.pages ?? []), ...concepts.flatMap((concept) => concept.pages)])].sort((a,b) => a-b);

  async function readPage(page: number) {
    const id = ++request.current;
    setLoading(page); setError(""); setSource(undefined);
    try {
      const original = await api<{page: number; text: string}>(`/episodes/${episode.id}/sources/${page}`);
      if (id === request.current) setSource(original);
    } catch (err) {
      if (id === request.current) setError(err instanceof Error ? err.message : "The source is unavailable.");
    } finally {
      if (id === request.current) setLoading(undefined);
    }
  }

  function resetPage() {
    request.current++;
    setSource(undefined); setLoading(undefined); setError("");
  }

  return <dialog ref={dialog} className="citation-dialog" aria-labelledby="citation-title" onClose={resetPage}>
    <div className="citation-heading">
      <div><h2 id="citation-title">Panel {selected?.number} sources</h2><p>{episode.source}</p></div>
      <form method="dialog"><Button type="submit" secondary autoFocus>Close</Button></form>
    </div>
    {concepts.length > 0 && <ul className="citation-concepts">{concepts.map((concept) =>
      <li key={concept.id}><strong>{concept.name}</strong><small> · {concept.pages.map((p) => `p. ${p}`).join(", ")}</small></li>
    )}</ul>}
    {pages.length === 0 && <p>This scene has no textbook citation.</p>}
    {pages.map((page) => <section className="citation-source" key={page}>
      <h3>{credit ? "PDF page" : "Source"} {page}{credit && episode.offline_demo && <small> · printed page {page - 11}</small>}</h3>
      {credit?.excerpts?.[String(page)] && <blockquote>{credit.excerpts[String(page)]}</blockquote>}
      {credit ? <a href={`${credit.url.split("#")[0]}#page=${page}`} target="_blank" rel="noopener noreferrer">Open textbook at PDF page {page}</a> :
        <Button secondary disabled={loading === page} onClick={() => void readPage(page)}>{loading === page ? "Loading source…" : "Read source text"}</Button>}
      {source?.page === page && <p className="source-page-text">{source.text || "This source page contains no extractable text."}</p>}
    </section>)}
    {error && <p role="alert">{error}</p>}
  </dialog>;
}

export default function Studio() {
  const [page, setPage] = useState<Page>("studio");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [doc, setDoc] = useState<Doc>();
  const [chapter, setChapter] = useState(0);
  const [predecessor, setPredecessor] = useState<string>();
  const [prefs, setPrefs] = useState<Preferences>(initial);
  const [file, setFile] = useState<File>();
  const [permission, setPermission] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [job, setJob] = useState<Job>();
  const [episode, setEpisode] = useState<Episode>();
  const [answers, setAnswers] = useState<number[]>([]);
  const [result, setResult] = useState<Result>();
  const [study, setStudy] = useState(false);
  const [citationPanel, setCitationPanel] = useState<Panel>();
  const citationDialog = useRef<HTMLDialogElement>(null);

  function cite(panel: Panel) {
    setCitationPanel(panel);
    citationDialog.current?.showModal();
  }
  const [light, setLight] = useState(false);
  const [size, setSize] = useState(18);
  const [panel, setPanel] = useState(1);
  const [resume, setResume] = useState(1);
  const [full, setFull] = useState(false);
  const [narrating, setNarrating] = useState(false);
  const [dragging, setDragging] = useState(false);

  function go(next: Page) {
    setError(""); setPage(next); window.scrollTo(0, 0);
  }
  async function refresh() {
    const [documents, stories] = await Promise.all([api<Doc[]>("/documents"), api<Episode[]>("/episodes")]);
    setDocs(documents); setEpisodes(stories);
  }
  useEffect(() => { void refresh().catch(() => {}); }, []);

  async function action(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch (err) { setError(err instanceof Error ? err.message : "Something went wrong."); }
    finally { setBusy(false); }
  }

  function choose(document: Doc, selected = 0, prior?: Episode) {
    setDoc(document); setChapter(selected); setPredecessor(prior?.id);
    setPrefs(prior?.preferences ?? initial); go("customize");
  }

  function sample() {
    void action(async () => {
      const source = await api<Doc>("/sample", {method:"POST"});
      choose(source); await refresh();
    });
  }

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file || !permission) return;
    await action(async () => {
      const data = new FormData();
      data.append("file", file); data.append("permission", "true");
      choose(await api<Doc>("/documents", {method: "POST", body: data}));
      await refresh();
    });
  }

  function start() {
    if (!doc) return;
    void action(async () => {
      const next = await api<Job>("/episodes", json({document_id: doc.id, chapter, preferences: prefs, predecessor}));
      setJob(next); go("generation");
    });
  }

  useEffect(() => {
    if (page !== "generation" || !job || ["ready", "failed"].includes(job.stage)) return;
    const connection = new EventSource(`${API}/episodes/${job.id}/events`);
    connection.onmessage = (event) => {
      const state = JSON.parse(event.data) as Job;
      setJob(state);
      if (["ready", "failed"].includes(state.stage)) {
        connection.close(); void refresh().catch(() => {});
      }
    };
    connection.onerror = () => setError("Progress connection interrupted. Reconnecting…");
    connection.onopen = () => setError("");
    return () => connection.close();
  }, [page, job?.id, job?.stage === "ready" || job?.stage === "failed"]);

  async function showEpisode(id: string) {
    const story = await api<Episode>("/episodes/" + id);
    if (story.stage !== "ready") {
      setJob(story); go("generation"); return;
    }
    setEpisode(story); setPanel(story.learning.panel); setResume(story.learning.panel);
    setAnswers(Array(story.payload?.storyboard.quiz.length ?? 0).fill(-1));
    setResult(undefined); setStudy(false); go("reader");
  }

  function open(id: string) {
    void action(() => showEpisode(id));
  }

  function openDemo() {
    void action(async () => {
      const demo = await api<Job>("/demo", {method: "POST"});
      await showEpisode(demo.id);
      await refresh();
    });
  }

  useEffect(() => {
    if (page !== "reader" || !episode?.payload) return;
    if (resume > 1) document.getElementById("panel-" + resume)?.scrollIntoView();
    const observer = new IntersectionObserver((entries) => {
      const current = entries.find((entry) => entry.isIntersecting);
      if (current) setPanel(Number(current.target.getAttribute("data-panel")));
    }, {threshold: 0.25});
    document.querySelectorAll("[data-panel]").forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [episode?.id, page, resume]);

  useEffect(() => {
    if (page !== "reader" || !episode) return;
    const timer = setTimeout(() => {
      void api(`/episodes/${episode.id}/learning`, json({panel}, "PATCH")).catch(() => {});
    }, 250);
    return () => clearTimeout(timer);
  }, [episode?.id, page, panel]);

  useEffect(() => {
    if (page === "reader") return;
    window.speechSynthesis?.cancel();
    setNarrating(false);
    setFull(false);
  }, [page]);

  function bookmark() {
    if (!episode) return;
    void action(async () => {
      const next = episode.learning.bookmark === panel ? null : panel;
      await api(`/episodes/${episode.id}/learning`, json({bookmark: next}, "PATCH"));
      setEpisode({...episode, learning: {...episode.learning, bookmark: next}});
    });
  }

  function narrate() {
    if (!episode?.payload || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    if (narrating) {setNarrating(false); return;}
    const slides = episode.payload.storyboard.panels.slice(panel - 1);
    slides.forEach((p, index) => {
      const utterance = new SpeechSynthesisUtterance([p.narration, ...p.dialogue].join(" "));
      const voice = speechSynthesis.getVoices().find(v => v.name.toLowerCase().includes(episode.preferences.language.toLowerCase()));
      if (voice) utterance.voice = voice;
      utterance.onerror = () => setNarrating(false);
      if (index === slides.length - 1) utterance.onend = () => setNarrating(false);
      speechSynthesis.speak(utterance);
    });
    setNarrating(true);
  }

  const ready = episodes.filter((story) => story.stage === "ready");
  const attempts = ready.flatMap((story) => story.learning.attempts.slice(-1));
  const total = attempts.reduce((sum, entry) => sum + entry.total, 0);
  const score = total ? Math.round(100 * attempts.reduce((sum, entry) => sum + entry.score, 0) / total) : null;
  const complete = ready.filter((story) => story.learning.furthest >= story.preferences.panels).length;
  const review = [...new Set(attempts.flatMap((entry) => entry.missed))];
  const board = episode?.payload?.storyboard;
  const stageLabels: Record<string,string> = {queued:"Queued",extracting:"Extracting knowledge",directing:"Developing the story world",storyboarding:"Writing the storyboard",validating:"Checking academic accuracy",illustrating:"Illustrating the panels",ready:"Episode ready",failed:"Generation paused"};
  const nav = [
    {to:"studio" as const, label:"Studio", icon:Layers3},
    {to:"library" as const, label:"Story library", icon:BookOpen},
    {to:"analytics" as const, label:"Learning progress", icon:BarChart3},
  ];

  function stories(items: Episode[]) {
    return items.length ? <div className="story-grid">{items.map((item) =>
      <button className="story-card" key={item.id} onClick={() => open(item.id)}>
        <div className="story-image">{item.stage === "ready" ? <img src={asset(item.id,"panel-1.png")} alt="" /> : <Sparkles size={32} />}</div>
        <div className="story-body"><span className="eyebrow">{item.preferences.genre}{item.offline_demo ? " · Offline demo" : item.sample ? " · Sample source" : ""}</span>
          <h3>{item.title}</h3><p>{item.stage === "ready" ? `Panel ${item.learning.panel} of ${item.preferences.panels}` : stageLabels[item.stage]}</p>
        </div>
      </button>,
    )}</div> : <div className="empty"><BookOpen size={24}/><h3>Your stories will live here</h3><p>Upload a chapter or generate one from the sample lesson.</p></div>;
  }

  return <div className={cn("shell", full && "full-shell")}>
    {!full && <aside className="sidebar">
      <button className="brand" onClick={() => go("studio")}><span className="logo"><Zap size={17} fill="currentColor"/></span>Zoomer<span>Span</span></button>
      <nav aria-label="Workspace">{nav.map(({to,label,icon:Icon}) => <button key={to} aria-current={page === to ? "page" : undefined} className={page === to ? "selected" : ""} onClick={() => {go(to); void refresh().catch(() => {});}}><Icon size={18}/>{label}</button>)}</nav>
      <div className="side-bottom"><button onClick={() => go("about")}><CircleHelp size={17}/> About ZoomerSpan</button><span><i/> Local workspace</span></div>
    </aside>}
    <main>
      {!full && <header className="top"><span><Layers3 size={16}/> Workspace <ChevronRight size={14}/> <strong>{page === "studio" ? "Studio" : ({upload:"Upload",customize:"Customize",generation:"Generation",reader:"Reader",quiz:"Assessment",library:"Story library",analytics:"Learning progress",about:"About"} as const)[page]}</strong></span><Button onClick={() => go("upload")}><Plus size={17}/> New story</Button></header>}
      <motion.div key={page} className={cn("content", page === "reader" && "reading-content")} initial={{opacity:0,y:5}} animate={{opacity:1,y:0}} transition={{duration:.2}}>
        {error && <div className="notice" role="alert">{error}</div>}
        {page === "studio" && <>
          <div className="page-heading"><h1>Story Studio</h1><p>Turn your study material into a story worth reading.</p></div>
          <section className="hero"><div className="hero-copy"><span className="eyebrow"><Sparkles size={14}/> CREATE A MANHWA</span><h2>Don't fight the attention span.<br/><em>Rethink education.</em></h2><p>Upload a chapter and see its ideas unfold through an original illustrated story.</p><div className="actions"><Button onClick={() => go("upload")}><UploadCloud size={17}/> Upload a document</Button><Button secondary disabled={busy} onClick={openDemo}>Read the offline demo <ArrowUpRight size={15}/></Button></div></div></section>
          <section className="section"><div className="section-heading"><div><h2>Your stories</h2><p>Pick up where you left off.</p></div><Button secondary onClick={() => go("library")}>View library <ChevronRight size={15}/></Button></div>{stories(episodes.slice(-6).reverse())}</section>
          <section className="stats"><div><BookOpen/><strong>{ready.length}</strong><span>Stories generated</span></div><div><Check/><strong>{complete}</strong><span>Chapters finished</span></div><div><BarChart3/><strong>{score === null ? "—" : score + "%"}</strong><span>Latest quiz accuracy</span></div></section>
        </>}
        {page === "upload" && <section className="narrow"><button className="text-button" onClick={() => go("studio")}><ChevronLeft size={17}/> Studio</button><div className="page-heading"><h1>Upload a document</h1><p>Choose a PDF, Word document, slide deck or text file up to 20 MB.</p></div>
          <form className="surface" onSubmit={upload}>
            <label className={cn("drop",dragging && "dragging")} onDragOver={(e) => {e.preventDefault();setDragging(true);}} onDragLeave={() => setDragging(false)} onDrop={(e) => {e.preventDefault();setDragging(false);setFile(e.dataTransfer.files[0]);}}>
              <input type="file" accept=".pdf,.docx,.pptx,.txt,.md" onChange={(e) => setFile(e.target.files?.[0])}/><UploadCloud size={30}/><strong>{file?.name ?? "Choose a file or drag it here"}</strong><span>PDF, DOCX, PPTX, TXT or Markdown</span>
            </label>
            <label className="check"><input type="checkbox" checked={permission} onChange={(event) => setPermission(event.target.checked)}/> I have permission to adapt this material.</label>
            <div className="actions"><Button disabled={busy || !file || !permission} type="submit">Extract chapters</Button><Button secondary type="button" disabled={busy} onClick={sample}>Use sample lesson</Button></div>
          </form>
          {docs.length > 0 && <div className="section"><h2>Uploaded sources</h2>{docs.map((source) => <button className="document" key={source.id} onClick={() => choose(source)}><FileText size={19}/>{source.name}<ChevronRight size={16}/></button>)}</div>}
        </section>}
        {page === "customize" && doc && <section className="narrow"><button className="text-button" onClick={() => go("upload")}><ChevronLeft size={17}/> Upload</button><div className="page-heading"><h1>Customize your story</h1><p>{doc.sample ? "Sample lesson · " : ""}{doc.name}{predecessor ? " · Continuing your series" : ""}</p></div>
          <div className="surface form-grid">
            <label className="wide">Source chapter<select value={chapter} onChange={(event) => {setChapter(Number(event.target.value));setPredecessor(undefined);}}>{doc.chapters.map((c,i) => <option key={i} value={i}>{c.title} · {c.start === c.end ? `Source ${c.start}` : `Sources ${c.start}–${c.end}`}</option>)}</select></label>
            {([
              ["genre",["Fantasy","Science fiction","Adventure","Mystery","Action","Slice of life"]],
              ["style",["Colored manhwa","Manga","Educational comic"]],
              ["level",["Beginner","Intermediate","Advanced"]],
              ["depth",["Quick overview","Standard","Comprehensive"]],
              ["panels",[8,10,12]],
              ["accessibility",["Standard","Plain language","Descriptive narration"]],
            ] as const).map(([key,options]) => <label key={key}>{({genre:"Genre",style:"Visual style",level:"Knowledge level",depth:"Learning depth",panels:"Episode length",accessibility:"Accessibility"})[key]}<select value={prefs[key]} onChange={(event) => setPrefs({...prefs,[key]:key === "panels" ? Number(event.target.value) : event.target.value})}>{options.map((option) => <option key={option} value={option}>{option}{key === "panels" ? " panels" : ""}</option>)}</select></label>)}
            <label className="wide">Language<input value={prefs.language} maxLength={40} onChange={(event) => setPrefs({...prefs,language:event.target.value})}/></label>
            <div className="wide actions"><Button disabled={busy || !prefs.language.trim()} onClick={start}><Sparkles size={17}/> Generate episode</Button></div>
          </div>
        </section>}
        {page === "generation" && job && <section className="narrow"><div className="page-heading"><h1>{stageLabels[job.stage]}</h1><p>Your generation job can continue while you browse the studio.</p></div><div className="surface">
          <progress max={100} value={job.progress} aria-label="Generation progress"/><p>{job.progress}% complete</p>
          <ol className="stages">{["extracting","directing","storyboarding","validating","illustrating"].map((stage,i) => <li key={stage} className={job.stage === stage ? "active" : ""}>{job.progress >= [24,40,52,60,100][i] ? <Check size={17}/> : <span className="stage-dot"/>}{stageLabels[stage]}</li>)}</ol>
          {job.error && <p role="alert" className="notice">{job.error}</p>}
          <div className="actions">{job.stage === "ready" && <Button onClick={() => open(job.id)}>Read episode</Button>}{job.stage === "failed" && <Button onClick={() => {
            const prior = episodes.find((e) => e.id === job.id);
            if (doc) go("customize");
            else if (prior) {
              const source = docs.find((d) => d.id === prior.document_id);
              if (source) {setDoc(source);setChapter(prior.chapter);setPrefs(prior.preferences);setPredecessor(prior.predecessor ?? undefined);go("customize");}
            }
          }}>Edit settings and retry</Button>}<Button secondary onClick={() => go("studio")}>Back to studio</Button></div>
        </div></section>}
        {page === "library" && <><div className="page-heading"><h1>Story library</h1><p>Return to your generated manhwa and episodes in progress.</p></div>{stories([...episodes].reverse())}</>}
        {page === "analytics" && <><div className="page-heading"><h1>Learning progress</h1><p>Review your reading and the concepts that need more practice.</p></div><section className="stats"><div><BookOpen/><strong>{ready.length}</strong><span>Available chapters</span></div><div><Check/><strong>{complete}</strong><span>Chapters finished</span></div><div><BarChart3/><strong>{score === null ? "—" : score + "%"}</strong><span>Latest quiz accuracy</span></div></section>
          <div className="surface section"><h2>Concepts to revisit</h2>{review.length ? <ul>{review.map((name) => <li key={name}>{name}</li>)}</ul> : <p>Concepts from missed quiz answers will appear here.</p>}</div>
          <div className="surface section"><h2>Reading by chapter</h2>{ready.map((story) => <div className="analytics-row" key={story.id}><span>{story.title}</span><progress value={story.learning.furthest} max={story.preferences.panels} aria-label={story.title}/><span>{story.learning.furthest}/{story.preferences.panels}</span></div>)}</div></>}
        {page === "about" && <section className="narrow"><div className="page-heading"><h1>About ZoomerSpan</h1><p>Don't fight the attention span. Rethink education.</p></div><div className="surface"><h2>Quality education, one story at a time</h2><p>ZoomerSpan supports the spirit of UN Sustainable Development Goal 4 by making educational material approachable through illustrated fiction, source-grounded study notes and practice.</p><p>The original sample lesson is available under CC0. Generated episodes link educational claims to the material you provide.</p><Button onClick={() => go("upload")}>Create a story</Button></div></section>}
        {page === "reader" && episode && board && <div className={cn("reader",light && "light")} style={{"--reader-size":size+"px"} as React.CSSProperties}>
          <div className="reader-tools"><Button secondary onClick={() => {go("library");void refresh().catch(() => {});}}><ChevronLeft size={16}/> Library</Button><Button secondary aria-pressed={!study} onClick={() => setStudy(false)}>Story mode</Button><Button secondary aria-pressed={study} onClick={() => setStudy(true)}>Study mode</Button><Button secondary aria-label={episode.learning.bookmark === panel ? "Remove bookmark" : "Bookmark panel"} onClick={bookmark}><Bookmark size={17} fill={episode.learning.bookmark === panel ? "currentColor" : "none"}/></Button>{episode.learning.bookmark && <Button secondary onClick={() => document.getElementById("panel-" + episode.learning.bookmark)?.scrollIntoView()}>Go to bookmark</Button>}<Button secondary aria-label="Toggle distraction-free reading" aria-pressed={full} onClick={() => setFull(!full)}><Maximize size={17}/></Button><Button secondary aria-label="Toggle light theme" onClick={() => setLight(!light)}>{light ? "Dark" : "Light"}</Button><Button secondary aria-label="Play or stop narration" aria-pressed={narrating} onClick={narrate}><Volume2 size={17}/></Button><label>Text size <input type="range" min={16} max={28} value={size} onChange={(e) => setSize(Number(e.target.value))}/></label></div>
          <CitationDialog episode={episode} selected={citationPanel} dialog={citationDialog}/>
          <progress className="reader-progress" value={panel} max={board.panels.length} aria-label="Current panel"/>
          <div className="reading-column"><header className="episode-title"><span className="eyebrow">{episode.preferences.genre} · {episode.offline_demo ? "Offline demo · Grade 5 science" : episode.sample ? "Sample source" : episode.source}</span><h1>{episode.title}</h1><p>{board.synopsis}</p>
            {episode.payload?.credit && <div className="source-credit"><p>{episode.payload.credit.note}</p><a href={episode.payload.credit.url} target="_blank" rel="noreferrer">{episode.payload.credit.label}</a>{episode.payload.credit.adaptable_edition && <> · <a href={episode.payload.credit.adaptable_edition} target="_blank" rel="noreferrer">CC BY edition</a></>}</div>}
            <div className="actions episode-actions">
              <LinkButton><a href="#chapter-summary">Summary</a></LinkButton>
              <LinkButton><a href="#chapter-flashcards">Flashcards</a></LinkButton>
              <Button secondary onClick={() => go("quiz")}>Chapter quiz</Button>
            </div>
          </header>
            {board.panels.map((p) => <article className="panel" id={"panel-"+p.number} data-panel={p.number} key={p.number}>
              <div className={cn("comic-frame", p.dialogue.length === 1 && p.dialogue[0].length <= 115 && "comic-frame-overlay")}>
                <button type="button" className="citation-image" aria-haspopup="dialog" aria-label={`View sources for panel ${p.number}. ${p.alt}`} onClick={() => cite(p)}>
                  <img src={asset(episode.id,`panel-${p.number}.png`)} alt={p.alt} loading={p.number < 3 ? "eager" : "lazy"} width={episode.offline_demo ? 508 : 1024} height={episode.offline_demo ? 380 : 1024}/>
                </button>
                {p.dialogue.length > 0 && <div className="comic-dialogue">{p.dialogue.map((line,i) => {
                  const speaker = line.match(/^([^:]{1,28}):\s+(.+)$/);
                  return <button type="button" className="dialogue" aria-haspopup="dialog" onClick={() => cite(p)} key={i}>{speaker ? <><strong>{speaker[1]}</strong>{speaker[2]}</> : line}<span className="sr-only"> · View sources</span></button>;
                })}</div>}
              </div>
              <div className="panel-copy">{p.narration && <button type="button" className="narration" aria-haspopup="dialog" onClick={() => cite(p)}>{p.narration}<span className="sr-only"> · View sources</span></button>}
              {p.pages.length > 0 && <button type="button" className="citation-link" aria-haspopup="dialog" onClick={() => cite(p)}><FileText size={15}/> Textbook {p.pages.length === 1 ? "citation" : "citations"}</button>}<Formula value={p.formula_latex}/>
              {episode.payload?.knowledge.concepts.filter((concept) => p.concept_ids.includes(concept.id)).map((concept) =>
                <details key={`${concept.id}-${study}`} open={study || undefined}><summary>{concept.name}</summary><div><p>{concept.definition}</p><p>{concept.example}</p>{concept.misconception && <p>{concept.misconception}</p>}<Formula value={concept.formula_latex}/><small>{episode.source} · Source {concept.pages.join(", ")}</small></div></details>)}
              {p.diagram && <p className="chain-diagram">{p.diagram}</p>}{study && p.pages.length > 0 && <small>Referenced source pages or sections {p.pages.join(", ")}</small>}</div>
            </article>)}
            <div className="surface" id="chapter-summary"><h2>Chapter summary</h2><ul>{board.summary.map((line,i) => <li key={i}>{line}</li>)}</ul><h3 id="chapter-flashcards">Flashcards</h3>{board.flashcards.map((card,i) => <details key={i}><summary>{card.front}</summary><p>{card.back}</p></details>)}
              <div className="actions"><Button onClick={() => go("quiz")}>Take the chapter quiz</Button><LinkButton><a href={asset(episode.id,"storyboard.json")} download>Storyboard JSON</a></LinkButton>
              {episode.predecessor && <Button secondary onClick={() => open(episode.predecessor!)}>Previous episode</Button>}
              {docs.find((d) => d.id === episode.document_id)?.chapters[episode.chapter+1] && <Button secondary onClick={() => {const source = docs.find((d) => d.id === episode.document_id); if (source) choose(source,episode.chapter+1,episode);}}>Continue to next chapter</Button>}</div>
            </div>
          </div>
        </div>}
        {page === "quiz" && episode && board && <section className="narrow"><button className="text-button" onClick={() => go("reader")}><ChevronLeft size={17}/> Reader</button><div className="page-heading"><h1>Chapter assessment</h1><p>{episode.title}</p></div>
          {board.quiz.map((q,i) => <fieldset className="surface question" key={i}><legend>{q.kind}</legend><h3>{q.prompt}</h3>{q.options.map((option,j) => <label className={cn("quiz-option",answers[i] === j && "chosen")} key={j}><input type="radio" name={"q-"+i} checked={answers[i] === j} disabled={!!result} onChange={() => setAnswers(answers.map((answer,k) => k === i ? j : answer))}/>{option}</label>)}{result && <div className="feedback"><strong>{result.feedback[i].correct ? "Correct" : "Answer: " + q.options[result.feedback[i].answer]}</strong><p>{result.feedback[i].explanation}</p><small>Source {q.pages.join(", ")}</small></div>}</fieldset>)}
          {result ? <div className="surface"><h2>{result.score} of {result.total} correct</h2>{result.missed.length > 0 && <p>Revisit {result.missed.join(", ")}.</p>}<div className="actions"><Button onClick={() => go("analytics")}>View learning progress</Button><Button secondary onClick={() => {setResult(undefined);setAnswers(answers.map(() => -1));}}>Try again</Button></div></div> :
            <Button disabled={busy || answers.some((a) => a < 0)} onClick={() => void action(async () => {setResult(await api<Result>(`/episodes/${episode.id}/quiz`,json({answers}))); await refresh();})}>Check answers</Button>}
        </section>}
      </motion.div>
    </main>
  </div>;
}
