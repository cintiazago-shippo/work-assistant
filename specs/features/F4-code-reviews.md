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
Design demo made before the milestone starts (2026-12-14) to show what's next: sample data, the app's current look (zinc + indigo, system font). The requirements above win where they differ; the slice that builds the page updates this preview. Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner).

**Review queue** — Requests from me and my teams sorted by priority score, with size, age, CI, AI review state and Snooze (REV-FR-01, 02).

![Review queue](images/F4-review-queue.png)

**Review workspace** — Files, diff with an inline finding (accept as comment, edit, dismiss), AI summary and risk, draft comments, and a submit box that posts nothing until clicked (REV-FR-03, 04, 05).

![Review workspace](images/F4-review-workspace.png)
