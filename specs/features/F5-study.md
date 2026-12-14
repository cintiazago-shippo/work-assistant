# F5 — Study

Status: Draft · Module: `study` · Context prefix: `STD`

## Purpose
Learn a subject efficiently: describe what I want to learn, let research agents find the
best articles, blog posts, papers, books, docs and videos, summarize each source, and
synthesize a study guide I can read, annotate and search later.

## Flow
1. **New subject**: title, goal ("understand X well enough to design Y"), depth
   (overview / deep dive), preferred source types, language, time budget, optional seed URLs.
2. `researcher` agent plans search queries, fans out sub-agents, collects candidate sources,
   de-duplicates and ranks by relevance/quality/recency.
3. For each selected source a sub-agent fetches and summarizes it: summary, key points,
   notable quotes (short), how it relates to the goal. (Books: summarize from available
   public info — TOC, reviews, author talks — and flag as "secondary summary".)
4. `synthesizer` agent produces the **subject summary**: overview, core concepts, comparison
   of viewpoints, recommended reading order, open questions, glossary.
5. I read, mark sources read, write notes, ask follow-up questions (agent answers grounded
   on collected sources, with citations).

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| STD-FR-01 | P0 | Create a subject with goal, depth, source-type filters, seed URLs. |
| STD-FR-02 | P0 | Run research: live progress (queries, sources found, summarizing n/m). User can stop early. |
| STD-FR-03 | P0 | Source list with type, title, author, date, relevance, per-source summary & key points, link to original; mark read/unread/skip. |
| STD-FR-04 | P0 | Subject summary (markdown) with citations to sources; regenerate after adding sources. |
| STD-FR-05 | P0 | Notes per subject and per source (markdown), searchable (full-text + semantic). |
| STD-FR-06 | P1 | Q&A on a subject grounded only on collected sources, answers cite sources. |
| STD-FR-07 | P1 | Add a source manually (URL or upload PDF) → summarized and merged. |
| STD-FR-08 | P1 | "Refresh" a subject: search for new sources since last run. |
| STD-FR-09 | P1 | Export subject (markdown/PDF) and "send to Confluence/Docs" (approval). |
| STD-FR-10 | P2 | Spaced-repetition flashcards generated from key points; study streaks feed F6 goals. |

## Non-functional
- STD-NFR-01: Every claim in the summary links to at least one source; sources without
  fetched content are marked as such.
- STD-NFR-02: Respect copyright — store summaries and short excerpts, not full copies of articles/books.
- STD-NFR-03: Research has a cost/time budget set per subject.

## Acceptance criteria
- **Given** a new subject "Event sourcing in Python", depth deep **when** research completes
  **then** I get ≥ 8 ranked sources of ≥ 2 types, each with a summary, and a subject
  summary with citations and a reading order.
- **Given** I write a note mentioning "snapshots" **when** I search "aggregate snapshotting"
  in the command palette **then** the note is found (semantic search).

## Design preview (M7)
Design demo made before the milestone starts (2026-12-14) to show what's next: sample data, the app's current look (zinc + indigo, system font). The requirements above win where they differ; the slice that builds the page updates this preview. Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner).

**Study subject** — Subjects with notes search, research progress with Stop, summary with citations, and sources with relevance and read state (STD-FR-02, 03, 04, 05).

![Study subject](images/F5-study-subject.png)
