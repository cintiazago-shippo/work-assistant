# F8 — Impact

Status: Approved (plan and design, 2026-12-16) · Module: `impact` · Context prefix: `IMP`
Milestone: M3.5 ([plan](../../docs/plans/M3.5-impact.md), decisions M3.5-D1…D7)

## Purpose
Show what I delivered in a period, not only **how much** (PRs, tickets, tasks) but **how
complex** it was, and let me walk my manager through it. Performance (F6) is private and about
my day; Impact is the one section **built to be shown to someone else**: I curate it, then
present it full screen or hand over a PowerPoint deck.

## User flows
1. Before a 1:1 I open **Impact** (⌘9). "Last month" is selected and compared with the month
   before. I read the summary and the complexity of what was delivered.
2. I go through **Highlights** (hardest first): pin the ones to talk about, hide noise, add a
   one-line note on the outcome ("cut p95 from 3.8 s to 0.9 s"). Where I disagree with the AI
   level I set my own.
3. In the meeting I press **Present** (⌘⇧P) and move through the slides with the arrow keys.
4. Afterwards I **Export .pptx** and send the deck.

## Data sources (read-only, M3.5-D1)
- **GitHub**: PRs I authored that were merged in the period, in the configured orgs (not only
  the app's repos), and PRs I reviewed (reviews, comment counts, first-response time).
- **Jira**: tickets assigned to me that reached Done in the period (type, points, epic,
  project, priority).
- **The app**: tasks done, their plans, agent runs and cost.
- **Nothing is written to GitHub or Jira** (SEC-NFR-14).

## Domain
- `Delivery` aggregate (UUIDv7): `source` (`github_pr` | `jira_issue` | `task`), external id
  and URL, title, repos, dates (opened, merged/resolved), **size** (additions, deletions,
  files, test files, repos, stacked PRs), **flow** (cycle time, review rounds, review comments,
  reviewers), Jira fields, **links** (PR ↔ ticket by key in title/branch/body; task ↔ PR through
  Tasks' outcomes), **rating** (`level`, `reason`, `source` ai|me, `ai_level` kept when I
  override, run id, rated_at, cost) and **curation** (`pinned`, `hidden`, `note`).
- `ReviewDone`: a PR I reviewed (repo, number, author, rounds, comments, first response).
- `ComplexityLevel` value object: Low · Medium · High · Very high, weights **1 · 2 · 3 · 5**;
  `weighted delivery` = the sum of the weights.
- Events: `Impact.DeliveryImported`, `Impact.DeliveryRated`, `Impact.RatingOverridden`,
  `Impact.DeliveryCurated`.

## Functional requirements
### Import and rating
| ID | P | Requirement |
|----|---|-------------|
| IMP-FR-01 | P0 | Import my merged PRs and the PRs I reviewed from GitHub (orgs from settings); first run reads the last 6 months, then a daily job and **Refresh**. |
| IMP-FR-02 | P0 | Import my Jira tickets that reached Done; link PRs to tickets by key and tasks to PRs through Tasks' outcomes. A ticket with its PRs is one delivery in the report; PRs without a ticket stand alone, grouped by repo. |
| IMP-FR-03 | P0 | Compute **size and spread** (lines, files, test files, repos, stacked PRs) and **flow** (cycle time first commit → last merge, review rounds, comments) per delivery (M3.5-D2). |
| IMP-FR-04 | P0 | Rate each delivery **once, when it's done**, with the `complexity-rater` agent: a level and a one-line reason that names the signals (M3.5-D6). The report only reads stored ratings. |
| IMP-FR-05 | P0 | **Override** a level ("My level"; the AI's level stays visible as "AI said …") and **Re-rate** one delivery. Unrated deliveries show *Rate*; a failed rating leaves the item unrated. |

### The section
| ID | P | Requirement |
|----|---|-------------|
| IMP-FR-10 | P0 | New top-level section **Impact** (⌘9), after Performance in the sidebar (M3.5-D3). Tabs: **Overview · By epic · By complexity · Reviews**. |
| IMP-FR-11 | P0 | **Period**: Last month (default), This month, Last 30 days, This quarter, Custom; **Compare with the previous period** on by default. |
| IMP-FR-12 | P0 | **Summary**: PRs merged, Jira tickets done, PRs reviewed, tasks done in the app, repos touched, lines changed (+/−, files, % tests), median cycle time, median review rounds, agent runs and cost — each with its change against the previous period (lower is better for cycle time and rounds). |
| IMP-FR-13 | P0 | **Complexity**: the level distribution for PRs and for tickets, the level definitions, and **weighted delivery** with its change, next to the count, so a month of fewer, harder deliveries reads as more. |
| IMP-FR-14 | P0 | **Highlights**: hardest first, with the level, reason, signals and links; per item **Pin**, **Note** and **Hide**. Pinned items lead the presentation, hidden ones never appear in it or in the export; *Show N hidden* brings them back. |
| IMP-FR-15 | P0 | **By epic**: one group per Jira epic (or project when there is no epic) with tickets, PRs, repos and weighted delivery; a table per group (delivery, level, size, flow, done); PRs without a ticket grouped by repo (M3.5-D5). |
| IMP-FR-16 | P0 | **By complexity**: every delivery in level order, hardest first. |
| IMP-FR-17 | P0 | **Reviews**: PRs I reviewed, comments, median first response, by author. |
| IMP-FR-18 | P0 | **Delivery panel** (right side): title, Jira/PR links and the linked task, level with reason, model and cost, *My level* and *Re-rate*, signals, PRs, and the presentation note, Pin and Hide. |

### Presenting
| ID | P | Requirement |
|----|---|-------------|
| IMP-FR-20 | P0 | **Present** (⌘⇧P): full screen, one slide at a time, ← → / Space to move, Esc to leave, slide counter and dots. Slides: title → summary → complexity → highlights (pinned first, with my notes) → one per epic → reviews → closing (optional "what's next" text). Light theme; links clickable (M3.5-D4). |
| IMP-FR-21 | P0 | **Export .pptx**: the same slides as a PowerPoint file, made locally and saved where I choose; charts as native, editable charts; links kept; nothing uploaded (M3.5-D7). |
| IMP-FR-22 | P0 | Every slide and the deck say "AI-assisted rating, reviewed by me". |

## Non-functional
- IMP-NFR-01: Read-only towards GitHub and Jira (SEC-NFR-14); tokens never leave the machine.
- IMP-NFR-02: The page opens from stored data in < 1 s for a month; imports and ratings run in
  jobs and never block it.
- IMP-NFR-03: Rating cost counts toward the daily agent budget; a per-item cap applies.
- IMP-NFR-04: Merged PRs don't change: their details are fetched once and cached.

## Agents & MCP
- New profile `complexity-rater` (read-only, no worktree, structured output `{level, reason}`):
  gets the ticket, PR descriptions, file list, diff stat and the most-changed hunks.

## Extension points used
- [x] routes  - [x] jobs (`impact.import`, `impact.rate`)  - [x] agent profiles  - [ ] MCP tools
- [ ] dashboard widgets  - [ ] search provider  - [x] settings panel (GitHub orgs)  - [x] nav entry

## Acceptance criteria
- **Given** 23 merged PRs and 14 Done tickets in November **when** I pick "Last month" **then**
  the summary shows 23 and 14 with their change against October, and the complexity bars add
  up to the same counts.
- **Given** a delivery rated Medium by the AI **when** I set "My level" to Low **then** the
  report, the presentation and the deck use Low, and the row says "rated by me (AI said
  Medium)".
- **Given** a hidden highlight **when** I present or export **then** it appears nowhere.
- **Given** I press ⌘⇧P **then** present mode opens on the title slide and Esc returns to the
  page where I was.

## Design preview (M3.5)
Design made before the milestone starts (2026-12-16) for review: sample data, the app's
current look (zinc + indigo, system font). The requirements above win where they differ; the
slice that builds each page updates this preview. Source:
[design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner),
row "M3.5 · Impact".

**Overview** — period filter with compare, summary with changes, complexity distribution and
weighted delivery, highlights with pin / note / hide and the AI's reason, by epic and reviews
(IMP-FR-10 to 14, 17).

![Impact overview](images/F8-impact-overview.png)

**By epic, with a delivery open** — a table per epic, an overridden rating ("rated by me"),
and the delivery panel with *My level*, *Re-rate*, signals and the presentation note
(IMP-FR-05, 15, 18).

![Impact by epic](images/F8-impact-by-epic.png)

**Present mode, highlights slide** — full screen, pinned items with my notes, slide counter
and keyboard hint; the .pptx export has the same slides (IMP-FR-20 to 22).

![Present mode](images/F8-impact-present.png)

## Open questions
- GitHub orgs (default `goshippo`), the 6-month backfill, and the rater's model and cap per
  item: to confirm before S3.5.1 / S3.5.3 (plan, "Assumptions to confirm").
