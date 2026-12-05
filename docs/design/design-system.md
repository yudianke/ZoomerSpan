# ZoomerSpan design system

Rules and tokens behind the [mockups](index.html). Open the [component sheet](components.html) to see every token and component state rendered with the real CSS (`assets/tokens.css`, `assets/mock.css`). Product rules (modes, XP, locks) live in the [product guide](../product.md); APIs in the [API reference](../api.md).

The current frontend uses Tailwind 4 with the tokens in `frontend/src/app/globals.css`. The tokens below keep those brand values and extend them. When implementing, add the new ones to the `@theme` block (for example `--color-paper`, `--color-highlight`) and keep the names in this document as the contract.

## 1. Principles

1. **Coursera clarity, comic soul.** The interface (library, syllabus, settings) is calm blue and white with generous space. The reading surface and the rewards borrow from print comics: warm paper, ink-black panel borders, hard offset shadows, screentone dots.
2. **The original text has one colour.** Yellow (`--zs-highlight`) marks source material and nothing else: the page tag on a panel, the highlighter in a speech bubble, the highlighted sentence in the PDF.
3. **Play, never punish.** No red for wrong answers, no hearts, no countdowns, no shaming copy. A miss is warm amber with a hint and an immediate retry.
4. **Every action answers at once.** Tap, type and toggle give feedback within 100 ms. Slow work (drawing a lesson) shows progress and finished panels as they arrive, never a blank spinner.
5. **Locks explain themselves.** A locked item always states the exact condition that opens it.
6. **Small screen first.** The reader is a phone experience that happens to scale up. Every mockup shows desktop and mobile.
7. **Reference mechanics, never artwork.** No existing work, character, logo or screen is copied. All art in the mockups is original placeholder SVG. The two characters (Nova and Pip) come from the repo's own demo fixture.

## 2. Colour

Brand values are existing (`globals.css`); everything else is new.

| Token | Hex | Use |
|---|---|---|
| `--zs-brand` | `#0056d2` | Primary actions, links, progress |
| `--zs-brand-dark` | `#00419e` | Hover and pressed |
| `--zs-navy` | `#00255d` | Headings, hero surfaces, selected chips |
| `--zs-sky` | `#f0f6ff` | Selected rows, calm fills |
| `--zs-soft` | `#f5f7f8` | Page background panels |
| `--zs-line` | `#dae1ed` | Borders, dividers, empty progress |
| `--zs-ink` | `#0f1114` | Body text |
| `--zs-muted` | `#5b6780` | Secondary text |
| `--zs-paper` | `#fbf7ee` | Reading surface (day) |
| `--zs-night` / `--zs-night-2` | `#0e1220` / `#171c30` | Reading surface (night) |
| `--zs-panel-ink` | `#14161f` | Panel borders, hard shadows, toasts |
| `--zs-highlight` | `#ffe066` | Source marking. Text on it: `--zs-highlight-ink` `#5a4500` |
| `--zs-xp` / `--zs-xp-bg` / `--zs-xp-ink` | `#f5a524` / `#fff4d6` / `#7a4b00` | XP, stars |
| `--zs-flame` / `--zs-flame-bg` | `#ff6a3d` / `#ffece4` | Streak |
| `--zs-success` / `--zs-success-bg` | `#1a7f4b` / `#e3f5ea` | Correct, completed |
| `--zs-retry` / `--zs-retry-bg` | `#b45309` / `#fff1dc` | "Not quite yet", error with a retry |
| `--zs-lock` / `--zs-lock-bg` | `#8a94a8` / `#eef1f6` | Locked |
| `--zs-m-attempted` / `familiar` / `proficient` / `mastered` | `#8a94a8` / `#3b82f6` / `#6f42c1` / `#d99a00` | Concept mastery ladder |

Rules:

- Text on `--zs-brand`, `--zs-navy`, `--zs-panel-ink` and `--zs-success` is white. All body text pairs reach WCAG AA (4.5:1). Status badges use the dark `-ink` or `-success` colours on their tinted background.
- Never convey state by colour alone: every status has an icon and a word (see SectionStatusBadge).
- Do not use red anywhere in the learning flow. Technical errors (a failing provider) use the amber retry colours with a "Retry" action.

## 3. Typography

Font: **Source Sans 3** (variable, weights 200 to 900), already in the app. A system sans-serif is the fallback. The PDF page in the mockups uses a serif only to imitate a textbook page; the real page is the rendered PDF image.

| Token | Size / weight | Use |
|---|---|---|
| `--zs-fs-3xl` | 44 / 900 | Series title, hero |
| `--zs-fs-2xl` | 32 / 800 | Screen titles, Module cleared |
| `--zs-fs-xl` | 24 / 800 | Section titles |
| `--zs-fs-lg` | 20 / 800 | Lesson and card titles |
| `--zs-fs-md` | 16 / 400 to 600 | Body, options |
| `--zs-fs-sm` | 14 / 600 | Metadata, helper text |
| `--zs-fs-xs` | 12 / 800, uppercase, +0.06em | Eyebrows, status badges, page tags |

Line height 1.45 for body, 1.1 to 1.25 for titles. Heavy weights (800 to 900) carry the comic feel; do not use italics except for sound-effect lettering and caption boxes. Speech-bubble text is 14 to 15 px at 700. Never set body text below 14 px; page tags and badges at 12 px are labels, not content.

## 4. Space, radius, shadow

**Space**: a 4 px grid. `--zs-s1` 4, `s2` 8, `s3` 12, `s4` 16, `s5` 24, `s6` 32, `s7` 48, `s8` 64. Cards use 16 to 24 px padding; screens use 40 px side padding on desktop and 16 px on mobile. Touch targets are at least 44 px high.

**Radius**:

| Token | Value | Use |
|---|---|---|
| `--zs-r-panel` | 3px | Comic panels and page thumbnails stay nearly square |
| `--zs-r-sm` | 6px | Buttons, inputs, chips |
| `--zs-r-md` | 12px | Cards, rows |
| `--zs-r-lg` | 16px | Large cards, sheets, modals |
| `--zs-r-pill` | 999px | Status, XP and streak pills |

**Shadow** has two families, and mixing them is the system's signature:

| Token | Value | Use |
|---|---|---|
| `--zs-sh-1/2/3` | soft blue-grey, 1/4/12 px lift | Interface elevation: cards, popovers, drawers |
| `--zs-sh-ink` | `4px 4px 0 --zs-panel-ink` | Comic objects: panels, covers, selected mode card, primary action (`go`) |
| `--zs-sh-ink-sm` | `2px 2px 0` | Page tags, badges, level chip |

A pressed `go` button moves 1 px toward its shadow. Panel and cover borders are 2.5 to 3 px `--zs-panel-ink`.

**Screentone** (`--zs-tone`): a 6 px grid of 1.1 px dots at about 22% navy. Use it on hero surfaces, module headers (fading out), locked thumbnails (over grayscale), covers and empty states. It is texture only; never put text on a dense tone without a solid plate.

## 5. Motion

Durations: `--zs-t-fast` 120 ms (hover, press, focus), `--zs-t-base` 200 ms (state change, toast in, mode card lift), `--zs-t-slow` 320 ms (progress fill, drawer, sheet). Easing: `--zs-ease` = `cubic-bezier(.2,.8,.2,1)` for everything.

Meaningful motion only:

- Progress bars animate their width when a value changes.
- CitationPeek slides in from the right (bottom sheet from below on mobile); the highlighted sentence pulses once, then holds.
- XpToast pops in, stacks its lines one by one and counts up; it leaves after 3 s.
- Module clear: stars pop in sequence, confetti falls once.
- The "Drawing" status shows moving stripes while a lesson generates.

**`prefers-reduced-motion: reduce`** (implemented in `assets/tokens.css` and required in the app):

- All durations collapse to about 0 ms; no transforms or parallax; scrolling is instant.
- No confetti, no star pop, no count-up, no moving stripes. The same information appears at once: final numbers, static stars, a static striped badge.
- Drawers and sheets appear without sliding. Highlights do not pulse.
- Audio never autoplays regardless of this setting.

The in-app reduced-motion toggle (`ReadingSettings`) overrides the system setting.

## 6. Layout and breakpoints

| Name | Width | Notes |
|---|---|---|
| Mobile | 360 to 639 | One column, tab bar (Library, Search, Progress, Settings), sheets from below |
| Tablet | 640 to 1023 | One or two columns; the source drawer is a bottom sheet below 768 |
| Desktop | 1024 and up | Content max width 1152; series page uses main plus 330 px side column; reader column 560 to 600 px |

The reader column is a single vertical stack of panels (webtoon) with 22 to 28 px between panels. A paged mode shows one panel at a time with tap zones. CitationPeek is 470 px on desktop (about 48% of width at most) and 60% height on mobile.

## 7. Accessibility

- Contrast: AA for text and for UI boundaries (inputs and cards use `--zs-line` plus a visible fill or shadow).
- Focus: a 3 px `#7aa8f0` ring with 2 px offset on every interactive element; never remove outlines.
- Comics: dialogue is live text over the art, `alt_text` describes each panel, reading order follows panel order. Speaker names are text.
- Page tags are real links with the label "Open source page 42".
- Quiz options are a radio group; the result is announced through `role="status"`.
- Shipped reading settings (`components/a11y`): text size, line spacing, Atkinson Hyperlegible and OpenDyslexic fonts, high contrast and reduced motion, plus a Comic/Text switch and read-aloud. They apply app-wide and are stored locally.
- All status uses icon plus word, not colour alone.

## 8. Voice and copy

- Plain, warm and short. Second person. "Pass the quiz to open the next lesson", not "You must complete the assessment".
- Wrong answer: "Not quite yet." plus a hint and a link back to the source. Never "Wrong" or "Incorrect".
- Locks: always the condition. "Finish “Energy = Power × Time” and pass its quiz first."
- Streaks: celebrate, never scold. "A freeze covered yesterday." "A fresh start today."
- Practice cards say "not scored" in the card itself.
- Numbers are specific: "8 min left", "260 XP to level 4".

## 9. Components

Names are the component names to use in `frontend/src/components`. "Code" shows where an existing implementation lives; **planned** means no implementation yet.

| Component | Purpose and states | Data | Code | Mockup |
|---|---|---|---|---|
| **ProgressBar** | Linear and ring progress. Variants: default, `done` (green), `xp` (amber), thin, thick. `role="progressbar"` with value | `percent`, `overall` | `components/progress/ProgressBar.tsx` (built); `components/work/ProgressBar.tsx` is the stand-in the series page still uses | all |
| **SectionStatusBadge** | `locked`, `available`, `in_progress`, `completed`, `generating`, `error`. Icon + word | progress `sections[sid].status`; library `generation` | `components/progress/SectionStatusBadge.tsx` (built, not yet on the series page); `components/doc/StatusDot.tsx` is what the series page uses | 02 |
| **LessonRow** | Thumbnail from the lesson's comic, EP number, title, learning goal, minutes, status, action. `current` has a blue spine; `locked` is greyscale with the unlock hint | sections + progress | `components/work/WorkPage.tsx` (extract) | 02 |
| **ModuleCard** | Module header with ring (done/total), eyebrow, title, minutes, lock note; collapsible | modules in progress view | `components/work/WorkPage.tsx` (extract) | 02 |
| **ModeSelector** | Two cards (Free, Challenge) with art, rules and radio; selected card lifts with ink shadow. Also a compact segmented switch | `mode`, `mode_chosen` | `components/progress/ModeSelector.tsx` (built, previewed at `/dev/progress`, not yet on the series page; `lib/learning.ts` has `setMode`) | 03, 02 |
| **Cover** | Series cover with spine and ink shadow, optional status badge | document, generated art | `components/Cover.tsx` (restyle) | 01 |
| **ComicPanel** | Ink-bordered panel with art, bubbles, optional PageTag. States: loading (tone placeholder), ready, failed (labeled placeholder, never presented as final art) | chapter panel | `components/comic/` | 04, 05 |
| **SpeechBubble** | Speaker label, text, tail left/right, `caption` variant; `<em>` highlight from `emphasis` | `dialogue`, `emphasis` | `components/comic/` | 04 |
| **PageTag** | Yellow flag "p.42" at the panel corner; hover tilts 2 degrees; opens CitationPeek | `source.page` | `components/comic/ComicSection.tsx` (restyle) | 04 |
| **CitationPeek** | Side drawer (desktop) or bottom sheet (mobile): page image, highlighted quote, previous/next page, "Open full reader". Esc and scrim close it | `source`, pages API | `components/page-reader/CitationPeek.tsx` | 04 |
| **PageReader** | Full original: thumbnails, text layer, zoom, find, figures, contents | pages API | `components/page-reader/PageReader.tsx` | 08 |
| **Quiz** | Question card, options (default, selected, correct, not quite yet), feedback, dots, check/continue. Variants: `practice` (unscored, inline) and `final` (scored, with pass mark and unlock strip) | quiz API | `components/quiz/SectionQuiz.tsx` (scored), `components/quiz/InlineCheck.tsx` (practice) | 05, 06 |
| **XpToast** | Dark toast listing XP events (`xp_breakdown`), also level-up and streak lines. Auto-dismiss 3 s; `role="status"` | progress POST response | `components/progress/XpToast.tsx`, `LevelUp.tsx`, `RewardLayer.tsx` (mounted in the comic reader) | 04, 06 |
| **XpChip / StreakChip / LevelBadge** | Header counters. Streak states: new, active, at risk, freeze ready, restart | `/api/me/stats` | `components/progress/StreakBadge.tsx` (built); the header shows XP and streak from local data today | 01 |
| **MasteryChip** | attempted, familiar, proficient, mastered, colour dot + word | progress `concepts` | **planned** (concept levels appear in `ModuleResult`) | 02, 07, 09 |
| **Badge** | Medal tile with icon and title; locked variant is dashed grey | `badges`, `badge_catalog` | **planned** (badge titles appear in `RewardLayer`) | 07 |
| **ModuleClear** | Settlement: stars, score, XP, time, streak, level bar, badges, concept levels, next Module action | `module_result` | `components/progress/ModuleResult.tsx` (mounted in the comic reader) | 07 |
| **MiniPlayer** | Docked player: disc, title, source tag (Spotify or YouTube), prev/play/next/volume; compact variant for mobile top bar. Never autoplays | settings | `components/audio/MiniPlayer.tsx` (shipped, mounted on lesson pages) | 04 |
| **ConceptChips / ConceptLink** | Concept links under a lesson and inside text | `/api/concepts?section_id=` | `components/knowledge/` | 08, 09 |
| **ConceptWiki / ConceptGraph / SearchView** | Concept page, map, search results with `<mark>` | knowledge API | `components/knowledge/` (restyle) | 09 |
| **CastPicker** | Characters, art style and genre | cast API | `components/cast/CastPicker.tsx` | 02 |
| **ProviderCard / ConnectionTest** | Provider profile radio cards; per-capability fields with Test connection and a result status | settings API (planned) | **planned** | 10 |

State matrix every interactive component must cover: default, hover, focus, pressed, disabled, loading, empty, error. Components that show server data also need the "offline or demo data" state, which uses the amber `Demo data` badge already in `ModeBadge`.

## 10. Using the mockups

- Each file in `screens/` is plain HTML and CSS with no scripts. Open it directly in a browser. Sheets are 1780 px wide; zoom out for smaller windows.
- Class names in `assets/mock.css` use the prefix `z-` and match the component names above; lift styles into the app rather than copying markup.
- To change a token, edit `assets/tokens.css` and re-open the pages; everything reads the variables.
- Screenshots of every screen are in `shots/` (thumbnails) and the README hero is `hero.png`.
