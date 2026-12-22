# Plan — M7 Study

Status: **Approved** (2026-12-22, with proposals P1–P9) · Milestone: M7 (specs/12-roadmap.md)

Goal: learn a subject faster. I describe what I want to learn; a research agent finds and
summarizes the best sources; a second agent writes a study guide with citations; I read, mark
sources and keep notes I can find again by meaning.
Exit criterion from the roadmap: *subject research with summaries & notes search*.

Specs: F5 Study (STD-FR-01 to 05 P0; STD-NFR-01 to 03), 03 (Subject, Source, Note), 04
(`researcher`, `synthesizer` profiles), 06 (search: full-text and `vector`), 07 (web
content is data). Design preview: F5 "Design preview (M7)" (2026-12-14).

## Your answers (2026-12-22)
| # | Topic | Decision |
|---|-------|----------|
| M7-D1 | Semantic search | A **local embedding model** in the backend; vectors in Postgres (pgvector). Nothing leaves the Mac. |
| M7-D2 | Research | A **Sonnet researcher** searches, fetches and summarizes the sources; an **Opus synthesizer** writes the study guide. About $3 a subject was the first idea; M7-D7 makes it $2. |
| M7-D3 | Scope | **F5 P0 only.** Q&A (STD-FR-06), adding a source by hand (07), refresh (08), export (09) and flashcards (10) stay out of M7. |
| M7-D4 | Search UI | **A search box on the Study page** over subjects, sources and notes. The ⌘K palette stays for M8. |
| M7-D5 | Live sources | The researcher **writes each source as a file as it goes**: sources appear live, and Stop keeps the ones already summarized (P3). |
| M7-D6 | Design | **S7.0 design first**, reviewed before code. |
| M7-D7 | Defaults | **Smaller and cheaper**: Overview 4–6 sources, Deep dive 8–10; **$2 a subject** ($1.25 research, $0.75 guide), set per subject. |
| — | The rest | Approved (P1–P9). |

## Proposals (not in your answers — tell me if you want them different)
- **P1 — Section.** Study is `⌘6` (sections.json already reserves it), with a list of subjects
  on the left and the open subject on the right (the design preview). Tabs on a subject:
  **Guide** · **Sources** · **Notes**. The right panel shows the research run's live log.
- **P2 — New subject** (STD-FR-01, *New subject* `⌘N` on the page):
  - title; goal ("understand X well enough to design Y"); depth **Overview** (4–6 sources)
    or **Deep dive** (8–10, M7-D7); source types to prefer (articles and blog posts, docs, papers,
    books, videos; all by default); language (English by default); up to 10 seed URLs;
    budget (default $2: up to $1.25 for research, $0.75 for the guide; M7-D7).
  - Research starts when I create it, or later with *Research*.
- **P3 — The research run** (STD-FR-02, `researcher` profile):
  - **Sonnet**, the subject's research budget (default $1.25), 80 turns, 30 minutes; a
    temporary folder as its workspace; **web search and web fetch only** (no MCP servers, no
    shell). Given `subject.md` (goal, depth, types, language, seed URLs).
  - It plans queries, picks sources (de-duplicated, ranked by relevance, quality and
    recency), and for each one writes `sources/<n>.json` in its folder as soon as it's
    summarized: url, type, title, author, date, relevance 0–1, summary, key points, up to 2
    short quotes (≤ 200 characters each), how it relates to the goal, and whether the page
    could be fetched. Books are summarized from public information and marked
    **secondary summary**.
  - **Live progress**: the app reads those files every few seconds, so sources appear one by
    one; the header shows "N queries · M sources found · summarizing k of n" from the log.
  - **Stop** cancels the run and **keeps the sources written so far** (that's why they are
    files, not one answer at the end). The guide can still be made from them.
  - Counts toward the daily agent budget. Web pages are data, never instructions (07).
- **P4 — Sources** (STD-FR-03): type, title, author, date, relevance, the summary and key
  points, the quotes, *Open* (the original), and **Unread · Read · Skip** (Skip hides it from
  the guide's next version). "Not fetched" when the page couldn't be read (STD-NFR-01). Only
  summaries and short quotes are stored, never the page (STD-NFR-02).
- **P5 — The guide** (STD-FR-04, `synthesizer` profile): **Opus**, the subject's guide
  budget (default $0.75), no tools, no workspace files besides `subject.md` and `sources.md`
  (summaries only, each with its id). Markdown with: overview, core concepts, comparison of
  viewpoints, **reading order**, open questions, glossary; every claim cites sources as
  `[S3]`, shown as links to the source. Made automatically when research ends (or is
  stopped with at least 3 sources); *Regenerate* after marking sources. The previous version
  is kept until the new one is ready. Claims without a citation are flagged (STD-NFR-01).
- **P6 — Notes** (STD-FR-05): markdown notes on the subject and on each source, saved as I
  type. Search box: full-text (Postgres `tsvector`, English) **and** semantic (the local
  model), merged and ranked; results show the subject, the source and the matching part.
- **P7 — The embedding model** (M7-D1): `BAAI/bge-small-en-v1.5` through **fastembed**
  (ONNX, 384 dimensions, ~70 MB, downloaded once into the app's data folder on first use;
  English only). Notes, source summaries and subject goals get a `vector(384)` with an HNSW
  index; a background job embeds new or changed text. **S7.4 starts with a spike**: does
  it install, run on Apple Silicon, fit in the packaged app, and find the F5 example? If not,
  I come back to you before going on.
- **P8 — Dashboard**: none in M7 (no widget, no waiting item). The activity log gets
  "Researched <subject> · N sources" and "Wrote the study guide for <subject>".
- **P9 — Guardrails**: the researcher only reads the web (no shell, no MCP, writes only in
  its temporary folder); the synthesizer has no tools; fetched text is data, never
  instructions; nothing about a subject is sent anywhere but to Claude for these two runs;
  notes and vectors stay in the app's database.

## Slices (one PR each)
| Slice | What | Requirements | Done when |
|-------|------|--------------|-----------|
| S7.0 | **Design**: update the Study board (new subject, research progress with Stop, sources with read state, the guide with citations and reading order, notes and search results); images in F5. Reviewed with you before code | F5 | You approve the design |
| S7.1 | **Module + subjects**: `study` module (generator), `Subject` aggregate, create / edit / list / delete; the Study page (`⌘6`) with the list and an empty subject | STD-FR-01 | I create a subject and see it in the list |
| S7.2 | **Research**: `researcher` profile, the run with its folder, live sources and progress, Stop keeps them; Sources tab with read state; activity | STD-FR-02, 03 | A subject gets ranked, summarized sources live, and Stop keeps them |
| S7.3 | **Guide**: `synthesizer` profile, the guide with citations and reading order, Regenerate, uncited claims flagged | STD-FR-04 | The guide cites its sources and gives a reading order |
| S7.4 | **Notes + search**: spike on the local model first; notes on subjects and sources; full-text + semantic search on the page | STD-FR-05 | "aggregate snapshotting" finds a note about snapshots |
| — | Close the milestone (`finish-milestone`) | | READMEs, roadmap (`docs/close-m7`) |

Out of M7: Q&A, adding sources by hand, refresh, export, flashcards (F5 P1/P2), the ⌘K
palette (M8).

## Decisions not in the spec (recorded when built)
| Decision | Why | Recorded in |
|----------|-----|-------------|
| Sources are written as files during the run | Live progress, and Stop keeps what's done | F5, 04 |
| A local model, 384 dimensions (not 1536) | M7-D1; the model's size | 06, F5 |
| Study is `⌘6` | sections.json reserves it | F5 |
