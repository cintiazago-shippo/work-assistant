# F4 — Code Reviews

Status: Draft · Module: `reviews` · Context prefix: `REV`

## Purpose
Keep the review queue healthy and make each review faster and better: one queue for all
PRs waiting on me, an AI pre-review that highlights risk, and a comfortable place to
write comments that are posted only when I decide.

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| REV-FR-01 | P0 | Sync review requests (me + my teams) from GitHub every N minutes and on demand; show repo, author, title, size, age, CI status, draft flag. |
| REV-FR-02 | P0 | Queue sorted by priority score (age, size, author is blocked, label `urgent`, team requested) with manual reorder/snooze. |
| REV-FR-03 | P0 | Start `pr-reviewer` agent on a PR → AiReview: summary of change, risk level, findings by file/line (bug, security, perf, test gap, style), suggested comments. |
| REV-FR-04 | P0 | Review workspace: PR description + AI summary, file diff viewer with findings inline; accept a finding as a draft comment, edit, or dismiss. |
| REV-FR-05 | P0 | Submit review (comment / approve / request changes) with selected draft comments — requires explicit click; posted via GitHub MCP. |
| REV-FR-06 | P1 | Checkout PR in a temp worktree to run tests or let the agent run them. |
| REV-FR-07 | P1 | "My PRs" tab: my open PRs, review status, unresolved comments; button to start an agent that addresses comments (handled in F3 task context). |
| REV-FR-08 | P1 | Custom review checklists per repo (e.g. migrations, feature flags) fed to the agent. |
| REV-FR-09 | P2 | Review stats: time-to-first-review, reviews per week (feeds F6). |

## Acceptance criteria
- **Given** I'm requested as reviewer on a PR **then** it appears in the queue within the
  sync interval and the Dashboard "Review queue" + "Waiting for you" update.
- **Given** the AI review finished **then** findings appear inline in the diff and none is
  posted to GitHub until I submit.
- **Given** I submit "request changes" with 3 selected comments **then** exactly those 3
  are posted, the request status changes, and `Reviews.ReviewSubmitted` is recorded.

## UI
Queue (list) → Review workspace (split: files tree | diff with inline findings | right
panel AI summary & draft comments). Shortcuts: `n`/`p` next/prev finding, `c` comment, `a` accept finding.

## Design preview (M5)
Approved 2026-12-18 (S5.0, docs/plans/M5-reviews.md, decisions M5-D1…D4 and P1–P6). Sample
data, the app's look (zinc + indigo, system font). Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP)
(private to its owner). Each slice that builds a page adds its as-built screenshot here.

**Review queue** (REV-FR-01, 02) — requests to me and to my teams (the team's name shown; All ·
Me · My teams), sorted by score; hovering a score shows its reasons with points. Drag or ⌥↑/↓ to
reorder; Snooze for 1 hour, until tomorrow or until new commits; Refresh and when it last
synced. AI review column: *AI review* (not run), *Running…*, findings and risk with model and
cost, or *For an older commit · Run again*. An `urgent` label shows as a chip; draft PRs are
grouped at the bottom; a PR with my drafts says so. PRs leave when the request is gone.

![Review queue, design S5.0](images/F4-review-queue-s5.0.png)

**Review workspace** (REV-FR-03, 04) — files with finding counts | diff with findings inline
(severity · category, line, message, suggested comment; Dismiss, Edit, Accept as comment) and my
own comment on any line, saved as a draft as I type | right panel: AI summary, risk, commit,
model, cost and whether it read a checkout; findings by kind with what I did with them; *Run
again*; draft comments with a tick for the ones to post; Comment / Approve / Request changes,
a summary and *Post review…*. Keys: `n`/`p` finding, `a` accept, `c` comment, `]`/`[` file,
Esc back to the queue.

![Review workspace, design S5.0](images/F4-review-workspace-s5.0.png)

**Post review** (REV-FR-05) — exactly what goes to GitHub: the event, who it's posted as, the
summary and each ticked comment with its file and line. A comment whose line changed since it
was written is flagged; *Post review* waits until I check it (*Show the line* / *It still
fits*). Unticked comments stay as drafts.

![Post review preview, design S5.0](images/F4-review-post-s5.0.png)
