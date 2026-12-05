# ZoomerSpan

ZoomerSpan turns a chapter into an original illustrated lesson, with source references, a vertical reader and a quiz. The prototype uses Next.js, FastAPI, SQLite, OpenAI Structured Outputs, and the OpenAI Image API. See [the architecture](ARCHITECTURE.md) for the schema, API and workflow.

## Run locally

Use Node.js 20.9+ and Python 3.11+. From this directory:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
```

Set `OPENAI_API_KEY` in your shell or in the root `.env.local`. See `.env.example` for optional settings. Keep the key on the backend. The OpenAI project needs billing and access to the selected text and image models.

Run these in separate terminals:

```sh
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
npm --prefix frontend run dev
```

Open [the studio](http://localhost:3000). On the upload screen, select **Use sample lesson** to use the original CC0 gradient descent lesson, or upload a document you have permission to adapt. Pick a chapter and genre, then select **Generate episode**. This runs real model calls and incurs usage for the script, audit, cast sheet and each panel. All reading records and generated assets persist under `data/`.

## Scope

This is a single-user, local prototype. PDF text and outline extraction work with selectable text. Word and slides use section or slide references. Visual figures are counted for PDFs, with formulas taken from extractable text. Scans, embedded equation objects and figure interpretation require additional extraction. Study Mode provides explanations, LaTeX rendering, source references and descriptive captions. Quizzes use selectable answers and offer explanatory feedback. The next generated chapter uses the previous world and missed concepts as context. Results are model-reviewed and should be checked against the original source for instructional use.

Generated illustrations and jobs are cached for matching completed requests. A failed job can be retried from its settings. Use one backend worker. The API has no accounts and should be bound to localhost. Uploaded chapter text is sent to OpenAI for generation and academic review.

## Present without API credits

Start both local servers, then select **Read the offline demo** in the studio. “Nia and the Borrowed Frog” is a pre-generated Grade 5 episode with eight panels, source-referenced Study Mode, a chapter summary, flashcards, and a scored quiz. The artwork and storyboard ship with the repository. Select a panel image, a speech bubble or the narration to open its textbook citations. The demo initializes a local reader record and makes no OpenAI API requests.

The story and artwork are original. The science reference is Siyavula’s *Grade 5 Natural Sciences and Technology, Learner Guide A*, “Food chains.” Citations use physical PDF pages 91, 97 and 100 (printed pages 80, 86 and 89). The supplied PDF is CC BY-ND 3.0 and is linked as a reference. The demo was prepared against the separately licensed [unbranded CC BY 4.0 edition](https://www.siyavula.com/downloads/books/science/Gr5_NaturalSciences_Learner_Eng_CC-BY.epub) credited to Siyavula and listed in its [open textbook catalogue](https://www.siyavula.com/read).
