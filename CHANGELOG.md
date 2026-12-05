# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Section quiz: five question types (single, true/false, ordering, matching, short answer), concept and source-page bound items, adaptive difficulty with same-concept variants after a miss, configurable pass verdict (default 70%), retries with fresh variants, spaced-review mixing, inline practice checks, combo and points, wrong-answer links back to the source page and comic panel, and `quiz_attempts` logging via `record_attempt`.
- Multi-page PageReader (page image + selectable text layer, zoom, thumbnails, search, figure hotspots, citation highlight) with a mock pages API and a `/dev/page-reader` demo.
- Knowledge search (`/search`), concept wiki (`/wiki/[conceptId]`) and zoomable concept map (`/graph/[documentId]`), plus `ConceptLink` / `ConceptChips` for the reader; runs on mock data until the knowledge API lands (`NEXT_PUBLIC_KNOWLEDGE_MOCK=0` switches to the real API).
- Knowledge search (`/search`), concept wiki (`/wiki/[conceptId]`) and zoomable concept map (`/graph/[documentId]`), plus `ConceptLink` / `ConceptChips` for the reader; uses the real knowledge API and falls back to sample data when it is unavailable (`NEXT_PUBLIC_KNOWLEDGE_MOCK=1/0` forces mock/real).
- Visual engine with character references, web-sized panel storage, caching, labeled fallbacks, and four demo illustrations.

- Initial README describing the ZoomerSpan idea, with hero banner.
- AGENTS.md and CLAUDE.md with team commit-and-push rules and hackathon timeline.
- Task ownership and feature-branch workflow in AGENTS.md, matching issues #1–#4.
- Task 1 backend: persistent uploads, safe public chapter API, no-key energy demo, server-graded adaptive continuations, and live agent/visual adapters with bounded validation and timeouts.
- AI agents for knowledge extraction, story generation, academic validation and personalized follow-ups.
- Backend services accept Task 2's shipped knowledge/validation envelopes while preserving the public v1 API and honest live failure behavior.
- Integrated backend, AI agents and visual engine: matched agent return shapes to the backend contract and added their dependencies.
- Web frontend: landing page, drag-and-drop upload, vertical-scroll manhwa reader, graded quiz with adaptive next chapter, mastery progress and an offline sample.
- Restyled the web frontend as a clean learning-platform layout: sticky header, hero, feature panel, FAQ and course-style reader.
