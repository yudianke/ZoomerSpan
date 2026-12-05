const STATS = [
  ["PDF / TXT", "Bring your own chapter"],
  ["1 quiz", "at the end of every chapter"],
  ["2 paths", "Review or advance, based on your answer"],
];

const FEATURES = [
  ["📖", "Concepts drive the plot", "Key ideas are extracted first, then characters need them to move the story forward."],
  ["🔎", "Traceable to the source", "Every concept shows the page and excerpt it came from."],
  ["🎯", "Adapts to your answer", "Miss the question and the next chapter explains it again from a new angle."],
  ["📈", "See your progress", "Track which concepts you have answered correctly."],
];

const FAQ = [
  ["What can I upload?", "A PDF or UTF-8 text file up to 5 MiB. Only the first five PDF pages are used, and scanned pages without text are not supported."],
  ["Are the stories fact-checked?", "Live generation runs an academic validation step and each chapter shows its actual result. Demo chapters are labeled as not checked."],
  ["What is demo mode?", "It needs no API key. It supports the sample Renewable Energy lesson with the fantasy genre at beginner level, and shows placeholder art."],
];

export function Hero() {
  return (
    <>
      <section className="bg-sky">
        <div className="wrap grid items-center gap-8 pt-10 pb-20 md:grid-cols-2">
          <div>
            <h1 className="text-4xl font-bold leading-tight sm:text-5xl">Turn your textbooks into adventures.</h1>
            <p className="mt-4 text-lg">Read any chapter as a manhwa-style story, then prove you got it.</p>
            <ul className="mt-5 space-y-2">
              {["Upload a chapter of your own", "Pick a genre and difficulty", "Answer questions that shape what happens next"].map((item) => (
                <li key={item} className="flex gap-3"><span aria-hidden className="font-bold text-brand">✓</span>{item}</li>
              ))}
            </ul>
            <a href="#start" className="btn btn-primary mt-6">Get started</a>
          </div>
          {/* eslint-disable-next-line @next/next/no-img-element -- static demo art, already web sized */}
          <img src="/hero.webp" alt="Two ZoomerSpan characters exploring a meadow in a manhwa panel" className="max-h-112 w-full rounded-2xl object-cover" />
        </div>
      </section>
      <div className="wrap -mt-10">
        <dl className="grid divide-white/20 rounded-2xl bg-navy text-white max-sm:divide-y sm:grid-cols-3 sm:divide-x">
          {STATS.map(([value, label]) => (
            <div key={value} className="flex items-center gap-4 px-8 py-5">
              <dt className="shrink-0 text-3xl font-bold">{value}</dt>
              <dd className="text-sm">{label}</dd>
            </div>
          ))}
        </dl>
      </div>
    </>
  );
}

export function Features() {
  return (
    <section id="why" className="wrap mt-12">
      <div className="grid gap-8 rounded-3xl bg-sky p-8 md:grid-cols-2 md:p-12">
        <div className="self-center">
          <h2 className="text-3xl font-bold leading-tight">Learn with curiosity, not willpower.</h2>
          <p className="mt-3 text-muted">The same person who struggles with ten textbook pages can read 300 manga chapters in a few days. We put the lesson inside the story.</p>
        </div>
        <ul className="grid gap-6 sm:grid-cols-2">
          {FEATURES.map(([icon, title, text]) => (
            <li key={title}>
              <span aria-hidden className="text-2xl">{icon}</span>
              <h3 className="mt-2 font-bold">{title}</h3>
              <p className="text-sm text-muted">{text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Faq() {
  return (
    <section id="faq" className="wrap my-14">
      <h2 className="text-3xl font-bold">Frequently Asked Questions</h2>
      <div className="card mt-5 divide-y divide-line px-6">
        {FAQ.map(([question, text]) => (
          <details key={question} className="py-5">
            <summary className="font-bold">{question}</summary>
            <p className="mt-2 text-muted">{text}</p>
          </details>
        ))}
      </div>
    </section>
  );
}
