# Plan — M5 Reviews

Status: **Done** (2026-12-21, PRs #72–#78; approved 2026-12-18 with proposals P1–P6) · Milestone: M5 (specs/12-roadmap.md)

Goal: one queue for every PR waiting on my review, an AI pre-review that points at the risky
parts, and a comfortable place to write comments that reach GitHub only when I click *Post*.
Exit criterion from the roadmap: *review queue + AI review + submit*.

Specs: F4 Code reviews (REV-FR-01 to 05, P0), F1 (DSH-FR-02 "Waiting for you", the Review
queue widget, DSH-FR-03 "Review next PR"), 03 (ReviewRequest, AiReview, DraftComment), 04
(`pr-reviewer` profile, the GitHub facade), 07 (SEC-NFR-04, 05). Design preview: F4 "Design
preview (M5)".

## Your answers (2026-12-18)
| # | Topic | Decision |
|---|-------|----------|
| M5-D1 | Queue | **Requests to me and to my teams**: team requests show the team's name and score lower than ones sent to me. |
| M5-D2 | AI review | **When I click** *AI review*, on **Opus**, capped at **$2 a review**; it counts toward the daily agent budget. Nothing runs by itself. |
| M5-D3 | What the reviewer sees | **The diff plus a read-only checkout**: a temporary worktree of the PR head when the repo is under `~/dev/projects` (`WA_REPOS_ROOT`), so it can read the surrounding code; **diff only** when the repo isn't there (the review says so). |
| M5-D4 | AI marker | **No marker**: accepted findings become my comments, which I edit and post as my own review. |

## Proposals (not in your answers — tell me if you want them different)
- **P1 — Sync**: review requests in `WA_GITHUB_ORGS` (default `goshippo`) every **5 minutes** and
  on *Refresh*, read-only with my `gh` login (the existing GitHub facade, plus each PR's
  requested reviewers and teams to tell "me" from "my team"). A PR leaves the queue when the
  request is gone (I reviewed it, it was removed, or the PR merged or closed); a re-request
  brings it back. Drafts I've started are kept until I post or discard them.
- **P2 — Priority score** (REV-FR-02), shown as the default order with the reasons on hover:
  waiting time (most weight; +1 per business hour, capped at 3 days), small PRs first (a quick
  review unblocks someone), label `urgent` (+big), requested to me (+) vs my team (−), CI
  passing (+), the author blocked on it (another open PR of theirs is stacked on it) (+).
  Draft PRs sit at the bottom under "Drafts". *Snooze*: 1 hour, until tomorrow (the next work
  day, `WA_DAY_STARTS_AT`), or until new commits. Manual reorder by drag or `⌥↑/↓`, kept until
  the PR leaves the queue.
- **P3 — The AI review** (`pr-reviewer`): structured output — a summary of the change, a risk
  level (low / medium / high) with a reason, and findings `{file, line, side, severity
  (blocker / major / minor / nit), category (bug, security, performance, test gap, style),
  message, suggested comment}`. It gets the PR description, the diff and, with a checkout,
  read-only tools in the worktree (read, grep, `git log` / `git diff`); no network, no MCP
  writes, no shell beyond that. The worktree is a detached checkout of `pull/<n>/head`, removed
  when the run ends. Findings are tied to the head commit: after new commits the review shows
  "For an older commit — *Run again*".
- **P4 — Submitting** (REV-FR-05): *Comment*, *Approve* or *Request changes*, with the body and
  the draft comments I tick. *Post review* shows exactly what will be posted (each comment with
  its file and line, the body, the event) and posts it **only on that click**, as one GitHub
  review with inline comments, through `gh api` (the GitHub MCP stays read-only, as in Tasks).
  No automatic posting, no "post all" from anywhere else. If the PR moved since I wrote a
  comment, comments on lines that changed are flagged and posting asks me to check them first.
  Recorded as `Reviews.ReviewSubmitted` and in the activity log. → new **SEC-NFR-16** (15 was taken by S3.4b), the
  GitHub-write rule, like the Jira one.
- **P5 — The workspace** (REV-FR-04): a page per PR: files tree (with finding counts) | diff
  (unified, hunks expand) with findings inline | right panel: AI summary and risk, draft
  comments, the submit box. Accept a finding (it becomes a draft comment I can edit), edit, or
  dismiss; add my own comment on any line. Keys: `n` / `p` next / previous finding, `a`
  accept, `c` comment on the selected line, `]` / `[` next / previous file, Esc back to the
  queue. Drafts save as I type.
- **P6 — Dashboard**: the **Review queue** widget (top 5 by score, waiting time, size, AI
  state), review requests counted in **Waiting for you**, and *Review next PR* (opens the top
  one) in quick actions.

## Slices (one PR each)
| Slice | What | Requirements | Done when |
|-------|------|--------------|-----------|
| S5.0 ✅ | **Design**: update the Review queue and Review workspace boards (team requests, score reasons, snooze, the AI review states, the post preview), images in F4 — reviewed with you before code | F4 | You approve the design |
| S5.1 ✅ | **Module + sync**: `reviews` module (generator), `ReviewRequest` aggregate, sync job every 5 min and *Refresh*, me vs team, size, age, CI, draft flag; leaves / returns with the request; priority score, snooze, manual order; API; `Reviews.ReviewRequested` | REV-FR-01, 02 | `GET /reviews/queue` returns my requests in score order |
| S5.2 ✅ | **Queue page + dashboard**: Reviews (⌘5) list with score reasons, snooze, reorder, Refresh, drafts group; the dashboard widget, Waiting for you, *Review next PR* | REV-FR-01, 02, DSH-FR-02, 03 | The queue shows my requests and the dashboard counts them |
| S5.3 ✅ | **AI review**: `pr-reviewer` profile (Opus, $2, structured output), read-only worktree of the PR head (or diff only), findings stored per head commit, live log in the right panel, *Run again* | REV-FR-03 | *AI review* on a PR gives a summary, risk and findings by file and line |
| S5.4 ✅ | **Review workspace**: files tree, diff viewer with inline findings, accept / edit / dismiss, my own line comments, draft comments panel, keyboard | REV-FR-04 | I turn findings into draft comments in the diff |
| S5.5 ✅ | **Submit**: Comment / Approve / Request changes with the ticked drafts, the post preview, `gh api` review with inline comments, moved-line check, status and `Reviews.ReviewSubmitted`, activity; SEC-NFR-16 | REV-FR-05 | Exactly the comments I ticked are posted, only on my click |
| — ✅ | Close the milestone (`finish-milestone`) | | READMEs, roadmap (`docs/close-m5`) |

P1 items (checkout to run tests, My PRs tab, per-repo checklists) and P2 stats stay out of M5.

## Design (S5.0, 2026-12-18)
Boards on the design canvas (row "M5 · Reviews"), previews in
[F4](../../specs/features/F4-code-reviews.md#design-preview-m5): Review queue and Review
workspace (updated), Post review (new). Approved by you on 2026-12-18. Details the decisions
above didn't fix, shown in the design:
- The score tooltip lists each reason with its points.
- A PR with my unposted drafts says "1 draft comment" in the queue.
- The AI panel says what I did with each finding (accepted / dismissed).
- *Post review* stays disabled until a flagged comment (its line changed) is checked.

## Specs to update along the way
F4 (decisions, API, as-built screenshots per slice), 03 (ReviewRequest fields, DraftComment,
events), 04 (`pr-reviewer` profile and its tools), 07 (SEC-NFR-16), 08 (Reviews keys),
F1 (widget, Waiting for you, quick action), backend and desktop READMEs at the close.

## Decisions not in the spec
| Decision | Why |
|----------|-----|
| Posting goes through `gh api`, not the GitHub MCP | The MCP server is read-only by design (M2-D17); Tasks already writes this way, after a click |
| Findings are tied to a head commit | So stale findings never land on the wrong line |
| Snooze "until new commits" | The common reason to wait on a review |
