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
- `ReviewDone`: a PR I reviewed (repo, number, author, my states, my comments, first
  response); refreshed while the PR is open, frozen after.
- `ImportRun` (one row): cursor, last success, last error, retry time, what the last run added;
  Jira's own cursor and last error (S3.5.2).
- A ticket is a `Delivery` with `source = jira_issue` and `TicketInfo` (type, priority, points,
  project, epic, role); a PR keeps `head_ref` and `jira_keys` (S3.5.2).
- `ComplexityLevel` value object: Low · Medium · High · Very high, weights **1 · 2 · 3 · 5**;
  `weighted delivery` = the sum of the weights.
- Events: `Impact.DeliveryImported`, `Impact.DeliveryLinked` (a PR's keys read),
  `Impact.ReviewRecorded`, `Impact.ImportFinished`
  (activity `impact.import_finished`), `Impact.ImportChecked` (nothing new), `Impact.ImportFailed`;
  S3.5.3 `Impact.RatingStarted`, `Impact.DeliveryRated`, `Impact.RatingFailed`,
  `Impact.RatingPostponed`, `Impact.RatingOverridden`; S3.5.4 `Impact.DeliveryCurated`.

## The GitHub import (S3.5.1, docs/plans/M3.5-S3.5.1-github-import.md)
- **What it reads** (my `gh` login, GET only — IMP-NFR-01): in the orgs of `WA_GITHUB_ORGS`
  (default `goshippo`, M3.5-D8), my merged PRs (`is:pr is:merged author:@me merged:A..B`) and
  others' PRs I reviewed (`is:pr reviewed-by:@me -author:@me updated:A..B`), **one calendar
  month per search** (the search API stops at 1,000 results). For each new PR of mine: the PR,
  its files, commits, reviews and comments (review + conversation); for a PR I reviewed: its
  reviews and comments.
- **When**: the first run starts a minute after the app starts and reads the last
  `WA_IMPACT_BACKFILL_MONTHS` months (default 6, M3.5-D9), month by month, newest first; the
  page refreshes after each month. Then the job `impact.import` runs every day at 07:10 (my
  time zone), and *Refresh* runs it now (in the app, in the background; a second click while it
  runs is ignored; Refresh also replaces a first run that is still waiting). Later runs read from
  the cursor (the latest merge / first review imported) minus 2 days.
- **Once**: a merged PR is measured once, when imported (IMP-NFR-04); a PR I reviewed is
  looked at again while it's open (my new reviews) and frozen once merged or closed. A PR
  that is gone since the search (404) is skipped.
- **Measures** (IMP-FR-03): *test files* = under `test/`, `tests/`, `__tests__/`, `spec/`, or
  named `test_*`, `*_test.*`, `*.test.*`, `*.spec.*`; *stacked* = the base isn't the repo's
  default branch (unknown default: not stacked); *cycle time* = earliest commit author date →
  merge, or the PR's opening when commits can't be read (M3.5-D10); *review rounds* = 0
  without reviews, else 1 + the pushes (commit dates) that came after someone else's review and
  before the merge, each push counted once; *review comments* = review + conversation
  comments by others (not me, not bots); *reviewers* = distinct people, not bots, not me.
- **Reviews** (M3.5-D11): PRs by humans only (author `type: Bot` or a login ending in `[bot]`
  are skipped), any of my states (approved, changes requested, commented; only pending or
  dismissed reviews don't count); my comments; *first response* = PR opened → my first review
  (the review-request time isn't read).
- **Errors** keep what was imported: rate limit → "GitHub rate limit — continues at 10:42
  UTC" (a partial backfill starts over next time, skipping known PRs; a later run keeps its
  cursor); `gh` signed out → "… Sign in with `gh auth login`"; anything else → "The import
  failed: …". Shown next to *Refresh*.
- **Activity**: "Impact: imported 23 PRs and 31 reviews" only when a run brought something new.
- **API**: `GET /impact/deliveries?from&to` (merged in the range, newest first), `GET
  /impact/reviews?from&to` (my first review in the range), `GET
  /impact/summary?from&to&compare&previous_from&previous_to` (PRs merged and reviewed, repos,
  lines, files, % test files, median cycle time and review rounds; the previous period is the
  one given — the page sends the previous calendar month / quarter, or the same days of last
  month for "This month" — else the same number of days before), `GET /impact/status`, `POST
  /impact:refresh`. Periods are local calendar days, at most 400.
- **The page (a first, plain version; the full design is S3.5.4)**: Impact in the sidebar
  after Performance, **⌘9**; period buttons (Last month by default, This month, Last 30 days,
  This quarter, Custom with two dates) and *Compare with the previous period*; eight summary
  tiles with "▲ from 1" (green when better; lower is better for cycle time and rounds); tabs
  **PRs merged** (PR with link and "stacked", repo, +/−, files, tests, cycle time, rounds,
  merged) and **Reviews** (PR, author, my review, comments, first response); "Synced 2 h ago" /
  "Importing September 2026…" and *Refresh*; before the first import, an empty state that says
  what it reads, with *Import from GitHub*.

![Impact as built in S3.5.1](images/F8-impact-s3.5.1.png)

## The Jira import and links (S3.5.2, docs/plans/M3.5-S3.5.2-jira-import.md)
- **Which tickets** (M3.5-D12, D14 — all projects of the connected site): Done tickets
  resolved in the period that are **assigned to me**, or where **I'm in the `Copilot` field**,
  or that a **merged PR of mine mentions** (role *assignee*, *copilot*, *via my PR*; one role per
  ticket, in that order). "Done in the period" = Jira's resolution date. A **Done Epic** I'm on
  counts as a ticket too and also groups its children (M3.5-D15).
- **Fields found by name** once per app run (`view: evidence` maps custom fields by name):
  `Copilot` (a people field; on shippo.atlassian.net `customfield_11380`) and story points
  ("Story Points" / "Story point estimate"; blank when the site has none, M3.5-D13). Also read:
  type, priority, project, resolution date, parent, `Epic Link`.
- **Epic** of a ticket: its parent when that's an Epic, else its `Epic Link`, else its parent's
  epic (sub-tasks); an Epic has none. Parents are looked up once per run.
- **Same run as GitHub**, with Jira's own cursor (Jira may be connected later: its first run
  reads the whole backfill). Jira not connected, signed out or failing: GitHub still imports
  and the status shows "Jira: connect Atlassian in Settings → Integrations".
- **PR ↔ ticket**: keys (`ATP-7829`) in a PR's title, head branch (read upper-cased) and body;
  prefixes that only look like keys (`UTF-8`, `SHA-256`, `ISO-8601`…) are skipped, and only keys
  of **real tickets** are kept (imported, or found by `key in (…)` in any status; a mentioned
  ticket that's Done is imported *via my PR*). New PRs keep their branch and body from the
  import; PRs imported before S3.5.2 are read once more (branch and body only, 300 per run).
  A PR's keys are read once.
- **Task ↔ PR / ticket**: a task done within 60 days of the period, through its PR outcomes or
  its Jira key. Tasks record `done_at` (F3). Agent runs and cost per task come from the agents
  platform (`AGENT_RUN_COSTS`).
- **API**: `GET /impact/tickets?from&to` (key, title, type, priority, points, project, epic key
  and title, role, resolved time, PRs, task); `GET /impact/deliveries` adds `jira_keys` and
  `task`; the summary adds `tickets_done`, `tasks_done`, `agent_runs`, `agent_cost_usd`; the
  status adds `tickets` and `jira_error`. Activity: "Impact: imported 2 PRs, 5 tickets and 1
  review".
- **Page**: four more tiles (Tickets done, Tasks done, Agent runs, Agent cost — lower is better
  for cost); a **Tickets** tab (ticket with link and its task, type, points, epic, role, PRs,
  done); each PR shows its tickets and task; Jira's problem next to *Refresh*.

![Impact tickets as built in S3.5.2](images/F8-impact-tickets-s3.5.2.png)

## The complexity rating (S3.5.3, docs/plans/M3.5-S3.5.3-complexity-rating.md)
- **What gets a level** (M3.5-D16): **each PR and each ticket**. A ticket's rating also sees its
  PRs (titles and sizes). `level` = my level if set, else the AI's; weights 1 · 2 · 3 · 5.
- **Levels** (approved wording; the same text in the app, the deck and the rater's prompt,
  `GET /impact/levels`):
  - **Low** — A small, local change in familiar code: one area, little risk (a copy or config
    change, a small bug fix).
  - **Medium** — A feature or fix across a few files or layers of one service, with tests and a
    normal review.
  - **High** — Cross-cutting work: several modules or repos, an API or schema change, a
    migration, or tricky logic (concurrency, money, security); needs design decisions.
  - **Very high** — A new system or a risky change across services: architecture, a data
    migration with backfill, a hard production fix, or work with real unknowns resolved along
    the way.
- **The `complexity-rater` profile** (M3.5-D18): Sonnet, workspace none, read-only, no tools or
  MCP, **$0.25 an item**, 1 turn, 3 minutes; returns `{level, reason ≤ 160 characters}` naming
  the signals. "When unsure between two levels, pick the lower one."
- **What it gets** (all reads, IMP-NFR-01): a PR's description (first 4,000 characters),
  stacked or not, size, its ticket keys, the file list (most-changed first, at most 100) and
  **up to 400 lines of the most-changed files' diffs**, read from GitHub when it's rated, not
  stored; lock, generated, minified and vendored files (`*.lock`, `package-lock.json`, `go.sum`,
  `generated/`, `vendor/`, `dist/`, `*.min.*`, `*_pb2.py`…) are skipped for diffs. A ticket's
  key, type, priority, points, epic, description and its PRs' sizes (no diffs). Never review
  comments, reviewers or cycle time.
- **When** (M3.5-D6, D17): the job `impact.rate` rates items never rated, **newest first, 3 runs
  at a time**, after each import, after each automatic run ends, and every 30 minutes, until
  the day's automatic spend reaches `WA_IMPACT_RATING_DAILY_USD` (default **$5**; finished runs
  count). The 6 months already imported are rated the same way. Each item **once**: a stored
  rating is never redone automatically.
- **By me** (IMP-FR-05): *Rate* (unrated or failed) and *Re-rate* start one run now; they count
  toward the daily agent budget, not toward the $5. **Re-rate keeps my level** (M3.5-D19);
  *Clear my level* goes back to the AI's. A second Rate while one runs → 409.
- **Failures**: a failed run leaves the item unrated with *Rate* and the reason; the job doesn't
  retry it. Not failures (the item waits for the job): the daily agent budget used up (the run
  is paused by the agents platform → impact cancels it and stops automatic ratings until the
  next day), and a run interrupted by the app stopping. A PR or ticket that can't be read any
  more fails without a run; GitHub or Jira unavailable makes the job wait for its next time.
- **Model shown** with a rating: the profile's (`Sonnet`; a test keeps the two in step).
- **API**: `POST /impact/deliveries/{id}:rate` → 202 with the rating; `PUT
  /impact/deliveries/{id}/level` `{level | null, version}` (412 if stale); PRs and tickets gain
  `rating` (`level, state unrated|rating|rated|failed, ai_level, reason, model, cost_usd,
  rated_at, my_level, error`) and `version`; the status gains `rating` (`waiting, rating, rated,
  failed, spent_today_usd, daily_cap_usd`).
- **Page**: a **Level** column in the PR and Tickets tables with a chip — the AI's level, mine
  marked "· me", *Rating…*, *Rate*, or *Rate* with a warning (the error on hover); the chip
  opens a **rating popover** (reason, "rated by me (AI said …)", model, date and cost, *My
  level*, *Clear my level*, *Re-rate*, the definitions behind an info icon); "Rating 12 of 180 ·
  $1.40 of $5 today" next to *Refresh* while ratings wait.

![Impact complexity rating as built in S3.5.3](images/F8-impact-rating-s3.5.3.png)

## The page (S3.5.4, docs/plans/M3.5-S3.5.4-impact-page.md)
- **A delivery** in the report (IMP-FR-02, M3.5-D20) is a Done ticket with the PRs linked to it
  (wherever they were merged), at the **ticket's level**, or a merged PR linked to no imported
  ticket (its own level). A ticket delivery's size adds up its PRs (+/−, files, test files,
  repos, stacked); its cycle time runs from the earliest first commit to the last merge; review
  rounds are its PRs' most, comments and reviewers their sum. A ticket with no PRs has no size.
  A PR on two tickets shows under both. A PR whose ticket was resolved in another period shows
  in that period, with the ticket.
- **Complexity** (IMP-FR-13): two bars — every PR merged and every ticket done in the period,
  each at its own level, plus *not rated*; **weighted delivery** = the sum of the deliveries'
  weights (Low 1 · Medium 2 · High 3 · Very high 5), **each delivery once**; unrated ones count
  0 and are named ("3 not rated yet"); its change and the delivery count's change against the
  previous period.
- **Highlights** (IMP-FR-14, M3.5-D21): the **top 5** deliveries, pinned first, then hardest,
  then newest; *Show all* and *Show N hidden*. Each with its level, title (opens the panel),
  links ("CET-102 · 2 PRs in rating, rateService · task in the app"), "Why high: <reason>",
  signals and my note; *Pin* / *Unpin*, *Note* (inline), *Hide* / *Show*.
- **Curation** lives on the ticket of a ticket delivery, or the PR of a standalone one:
  `pinned`, `hidden`, `note` (one paragraph, up to 280 characters; empty clears it). **Hidden
  deliveries stay in every number** (M3.5-D23): hiding only keeps them out of the highlights,
  present mode and the export; the tables mark them *hidden*.
- **By epic** (IMP-FR-15, M3.5-D5, D22): a group per epic — **a Done Epic I delivered is its
  group's header** (its level on the header, counted once in the group) — then per project for
  tickets with no epic ("CET · no epic"), then per repo for PRs with no ticket ("No ticket ·
  goshippo/rating"); epics heaviest first. Each group: tickets, PRs, repos, weighted delivery,
  "Epic in Jira ↗", and a table (delivery, level, size, flow, done); the first three groups open.
- **By complexity** (IMP-FR-16): every delivery, hardest first, unrated last.
- **Reviews** (IMP-FR-17): PRs reviewed, comments, median first response, and by author (most PRs
  first; the Overview shows three and "N others").
- **The delivery panel** (IMP-FR-18), in the shell's right panel: title, the Jira / GitHub link,
  the task, type, points and done date; the rating (as in the popover: reason, "rated by me (AI
  said …)", model, date and cost, *My level*, *Clear my level*, *Re-rate*) or *Rate*; signals
  (size with tests, spread, cycle time, review); a ticket's PRs with their own level chips; *My
  note*, *Pin*, *Hide from the presentation*. A row, a highlight or the Epic's header chip opens
  it; Esc or ✕ closes it.
- **Tabs** Overview · By epic · By complexity · Reviews replace S3.5.1–2's PRs merged · Tickets ·
  Reviews; the summary tiles sit at the top of the Overview; "Ratings: AI-assisted, reviewed by
  me" under the filters. *Export .pptx* and *Present* sit in the header (S3.5.6, S3.5.5).
- **API**: `GET /impact/report?from&to&compare&previous_from&previous_to` — the page in one call
  (IMP-NFR-02): `deliveries` (kind, ref, title, url, done, type, points, group, task, rating,
  curation, version, size, flow, PRs with their ratings), `complexity`, `epics`, `reviews`;
  `PUT /impact/deliveries/{id}/curation` `{pinned?, hidden?, note?, version?}` (412 if stale, 422
  over 280 characters). Event `Impact.DeliveryCurated`.

![Impact overview as built in S3.5.4](images/F8-impact-overview-s3.5.4.png)

![Impact by epic with a delivery open, as built in S3.5.4](images/F8-impact-by-epic-s3.5.4.png)

## Present mode (S3.5.5, docs/plans/M3.5-S3.5.5-present-mode.md)
- **One deck** (`GET /impact/deck`, built from the same report as the page): present mode draws
  it and the .pptx export (S3.5.6) writes the same list. Slides in order: **title** (the period,
  "compared with …", my name) · **summary** (the eight tiles with their changes) · **complexity**
  (the PR and ticket bars, weighted delivery with its change) · **highlights** · **one per epic
  group** · **other work** · **reviews** · **closing** (deliveries, weighted delivery, PRs
  reviewed, my "What's next"). An empty period: title, summary and closing only.
- **Highlights** (M3.5-D24): pinned deliveries as cards (up to 4, with my note, the reason and
  signals), the rest of the top 5 as one-liners; with nothing pinned, the top 2 are cards.
- **Epic slides** (M3.5-D25): the 5 heaviest groups (weighted delivery, ties by title) get a
  slide each — the Epic's level on its header, "Epic done …", counts, "Epic in Jira ↗", its
  deliveries hardest first with my notes, at most 8, then "and N more"; the rest share one
  **Other work** slide (only when there are more than 5 groups). A group with nothing visible is
  skipped.
- **Hidden** deliveries are on no slide; the numbers keep them (M3.5-D23).
- **Footer** on every slide (IMP-FR-22): "<name> · AI-assisted rating, reviewed by me".
- **The name** (M3.5-D27): Settings → Impact → "Name on the slides" (up to 80 characters), stored
  in `impact.settings`; empty uses the suggestion — my Atlassian display name (new read-only
  `JiraGateway.me()` over `atlassianUserInfo`), else my GitHub name or login. `GET / PUT
  /impact/settings`.
- **What's next** (M3.5-D26): a box on the Overview, saved for the period shown (up to 1,000
  characters; empty removes it) in `impact.whats_next`. `GET / PUT /impact/whats-next?from&to`.
- **Presenting**: *Present* in the page header or **⌘⇧P** (Ctrl+Shift+P) on the Impact page.
  A full-screen overlay at 16:9, scaled to the screen, always light (M3.5-D4); the main window
  goes full screen (IPC `window:set-presenting`, only from the main window; it gets back the
  state it had), and leaving full screen with the OS's button ends present mode. Keys: → / Space
  / PageDown next, ← / PageUp back, Home / End, Esc leaves; counter "4 / 8", dots, "← → or Space
  to move". Links open in the default browser.

![Present mode, Highlights slide, as built in S3.5.5](images/F8-impact-present-s3.5.5.png)

![Present mode, title slide, as built in S3.5.5](images/F8-impact-present-title-s3.5.5.png)

## Export .pptx (S3.5.6, docs/plans/M3.5-S3.5.6-export-pptx.md)
- **The same deck**: `GET /impact/deck.pptx?from&to&compare&previous_from&previous_to` writes the
  `Deck` of `GET /impact/deck` (so present mode and the file never differ) through a `DeckWriter`
  port; the adapter uses **python-pptx** on this machine, nothing is uploaded (M3.5-D7). Hidden
  deliveries are not in the deck, so not in the file.
- **The look** (M3.5-D28): the present-mode layout on white 16:9 slides (1280 × 720 px, 13.33 ×
  7.5 in), the app's indigo levels, system font; every slide has the top bar ("Impact · November
  2026", "3 / 8"; the title slide shows the counter in its footer) and the footer
  "<name> · AI-assisted rating, reviewed by me" (IMP-FR-22).
  - **complexity**: a **native stacked bar chart** (Pull requests merged, Jira tickets done ×
    Low / Medium / High / Very high, plus Not rated when any), in the level colours, with values
    and a legend: editable in PowerPoint, Keynote and Google Slides. Weighted delivery and its
    change beside it.
  - Highlights as cards with my note in a yellow box; epic rows with level chips. pptx cannot
    measure text, so an epic slide's level chip leads the line under its heading.
  - Tickets, PRs and epics are real hyperlinks.
  - Shapes are flat: no theme shadow (also turned off for LibreOffice and Keynote).
- **Speaker notes** (M3.5-D29): per item its level, ref and title, "My note:", "Why:" (the
  AI's reason), signals and link; the tiles on the summary slide; What's next on the closing
  slide; the footer line on every slide.
- **File**: named from the deck's title ("Impact November 2026.pptx"; a custom period
  "Impact Nov 1 - Nov 20 2026.pptx"), sent as `Content-Disposition: attachment` (exposed by
  CORS so the renderer, another origin, can read it); properties
  title = the deck's title, author = my name on the slides, subject = the footer line.
- **Saving** (M3.5-D30): *Export .pptx* in the page header, left of *Present* ("Exporting…"
  while it runs). The page fetches the file, then IPC `file:save-deck` opens the native Save
  dialog (`.pptx` filter) in the folder I used last — kept in `userData/deck-export.json` —
  or Downloads the first time; a name typed without `.pptx` gets it. Cancel saves nothing and
  shows nothing. Then a note "Saved <name>" with **Open** (`file:open`, the default app) and
  **Show in folder** (`file:show`); errors show as "Couldn't export: …". Only the main window
  may call these, and Open / Show accept only paths saved in this session (SEC-NFR-03).
  e2e runs save to `WA_E2E_SAVE_DIR` without a dialog.

![The export as built in S3.5.6: complexity, highlights, an epic and the closing slide, rendered from the .pptx](images/F8-impact-export-s3.5.6.png)

![Export .pptx in the page header and the Saved note, as built in S3.5.6](images/F8-impact-export-saved-s3.5.6.png)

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
slice that builds each page updates this preview (S3.5.4 updated the Overview and By-epic
boards to its answers on 2026-12-17; the page as built is in "The page" above). Source:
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

**Present mode, the other slides (S3.5.5)** — title, complexity, one per epic group and closing
with my "What's next"; boards "present mode: title, complexity, an epic, closing" and "Present
button, What's next, name on the slides" on the design canvas.

![Present mode, the other slides](images/F8-impact-slides.png)

**Complexity rating (S3.5.3)** — the level chip in each PR and ticket row (AI level, my level
marked "me", *Rating…*, *Rate*, *Rate* with a warning when the last try failed) and the rating
popover: the reason, "rated by me (AI said …)", model and cost, *My level*, *Clear my level*,
*Re-rate*, and the level definitions behind the info icon (IMP-FR-04, IMP-FR-05). Board
"Impact — complexity rating" on the design canvas; as built: [The complexity
rating](#the-complexity-rating-s353-docsplansm35-s353-complexity-ratingmd).

![Complexity rating](images/F8-impact-rating.png)

## Open questions
- None open: the GitHub orgs and backfill were confirmed for S3.5.1 (M3.5-D8, D9), the rater's
  model and cap for S3.5.3 (M3.5-D18).
