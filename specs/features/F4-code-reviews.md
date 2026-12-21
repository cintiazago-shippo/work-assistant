# F4 — Code Reviews

Status: In progress (M5; S5.1 queue backend, S5.2 page and dashboard, S5.3 AI review, S5.4 review workspace, S5.5 posting built) · Module: `reviews` · Context prefix: `REV`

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
| REV-FR-05 | P0 | Submit review (comment / approve / request changes) with selected draft comments — requires explicit click; posted with gh's token through the app's one GitHub write facade (S5.5; the GitHub MCP stays read-only, SEC-NFR-16). |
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

## The queue (S5.1, docs/plans/M5-S5.1-review-sync.md)
- **Sync** (REV-FR-01, M5-D1, P1): search `is:pr is:open archived:false review-requested:@me
  org:<each WA_GITHUB_ORGS>` with my `gh` login (GET only); GitHub includes requests to my
  teams. For each PR: details (requested reviewers and teams, labels, size, head), CI (check
  runs + statuses of the head commit: any failure → failing, any not finished → running,
  else passing; none → none), open PRs whose base is its branch ("stacked"), and when it was
  requested — the latest `review_requested` timeline event for me or the team (the PR's
  creation if none). Requested "from my team" names only the requested teams I'm on
  (`GET /user/teams`, kept a day); without `read:org` every requested team is shown. Each sync
  reads every PR in full (≈5 calls a PR). Job `reviews.sync` every 5 minutes;
  `POST /reviews/queue:refresh` waits for a running sync, then syncs again (a cron run that
  finds one running skips). GitHub signed out or rate limited: the last queue stays, with
  `sync.error` (and `reset_at`).
- **Leaving and coming back**: a PR no longer found becomes inactive (`Reviews.RequestLeft`),
  keeping its row (drafts and the AI review survive); found again → active, `requested_at`
  anew (`Reviews.ReviewRequested`). Leaving clears the snooze and the manual order.
- **Score** (REV-FR-02, P2), each part a reason `{label, points}` (parts worth 0 not shown):
  | Part | Points |
  |------|--------|
  | Waiting since the request, weekday hours in `WA_TIMEZONE` ("Waiting 26 h", "Waiting 3 d" from 48 h) | +1 an hour, at most +72 |
  | Requested from me (only from my team: no points) | +15 |
  | Label `urgent` (any case) | +30 |
  | Open PRs stacked on it | +12 |
  | CI passing / failing | +10 / −10 |
  | Lines changed (+ and −) < 100 · < 500 · < 1000 · more | +10 · +7 · 0 · −5 |
- **Order**: snoozed ones set aside (counted, listed at `GET /reviews/queue/snoozed`); draft
  PRs in their own list after the others; within each, a manual `order_key` (set by *move*
  between its neighbours' keys or scores) wins over the score; ties go to the longest wait.
- **Snooze**: until a time in the future, until tomorrow (`{until_tomorrow: true}`: the next
  start of a work day, `WA_DAY_STARTS_AT` in `WA_TIMEZONE`; at 02:00 with days starting 04:00
  that is today's 04:00), or until new commits (ends when the head commit changes).
- **Back to score order**: `POST /reviews/{id}:unmove` clears my manual key (S5.2).
- **API**: `GET /reviews/queue` → `{items, drafts, snoozed, synced_at, sync: {running, error,
  reset_at}}`, each item: id, owner, repo, number, url, title, author, author_is_bot, to_me,
  teams, requested_at, waiting_hours, additions, deletions, changed_files, ci, labels, draft,
  stacked, status, score, reasons, moved, snooze; `GET /reviews/queue/snoozed`;
  `POST /reviews/queue:refresh`; `POST /reviews/{id}:snooze` `{until}` or
  `{until_new_commits: true}`; `POST /reviews/{id}:unsnooze`; `POST /reviews/{id}:move`
  `{before_id}` or `{after_id}`. Bad combinations and actions on a PR that left → 409.

## Reviews page and dashboard (S5.2, docs/plans/M5-S5.2-queue-page.md)
- **Reviews (⌘5)**: *Synced from GitHub 3 min ago* · *Refresh* · *Review next PR*; tabs All ·
  Me · My teams with counts (filtered on the page); *Snoozed · n* opens the snoozed list
  (when each wakes, *Unsnooze*). Table: drag handle and **Score** (hover or focus shows each
  reason with its points; "Moved by you") · **Pull request** (title → the review page (S5.4),
  `urgent` and Draft chips, repo #, "n stacked on it") · **Requested** (author; "You" or the
  team) · **Size** · **Waiting** · **CI** · *Snooze* (For 1 hour · Until tomorrow · Until new
  commits) and, on a moved row, *Back to score order*. Drafts in their own table below. The
  AI review column arrives with S5.3; since S5.4 a PR opens on its review page, and the
  subline says "· 2 draft comments" while it has drafts.
- **Keys**: `j`/`k` (or ↓/↑) row, `Enter` open the review page, `s` snooze menu, `⌥↑`/`⌥↓` move (also drag).
- **States**: loading; empty "Nothing is waiting on your review."; GitHub signed out → the
  reason, "Showing the queue from the last sync.", *Open Settings*; rate limited → "until
  15:42".
- **Dashboard**: **Review queue** widget (order 30; top 5: title, repo, waiting, size, who
  asked, CI; "+N more"; "Nothing waiting on your review."); **Waiting for you** lists the top
  3 ("Review · {title}", "{repo} · waiting 26 h") and "+N more reviews" → Reviews (S5.2-D3);
  quick action **Review next PR** with no shortcut (S5.2-D1), disabled with "Nothing waiting
  on your review" when the queue is empty. Quick actions may render their own button
  (`QuickAction.component`) for that.

![Reviews page, as built in S5.2](images/F4-reviews-page-s5.2.png)

## AI review (S5.3, docs/plans/M5-S5.3-ai-review.md)
- **When**: only on *AI review* (M5-D2); one running per PR; *Run again* when the last one is
  done, failed, cancelled or for an older head commit. `pr-reviewer` on Opus, $2, 60 turns,
  20 min; counts toward the daily agent budget.
- **What it reads**: `pr.md` (title, author, branches, head commit, labels, description, files
  not shown) and `diff.patch` (each file's patch; a binary file, one GitHub doesn't diff or
  one over 2,000 changed lines is left out and named in `pr.md`), as context files deleted
  when the run ends. **Checkout** (M5-D3): the clone under `WA_REPOS_ROOT` (up to two levels
  deep, by `remote.origin.url`, kept a day) gets `git fetch --no-tags origin pull/<n>/head`
  (objects only: no branch or ref is left) and the run reads a detached read-only worktree
  at that commit. No clone or a failed fetch → diff only, with the reason ("no clone of
  goshippo/api under ~/dev/projects", "couldn't fetch the PR into api"). No MCP servers: no
  network.
- **Result**: summary, risk and reason, up to 30 findings (severity · category, file, line,
  side, message, suggested comment). Lines an inline comment can go on are worked out from
  the patches; a finding elsewhere is a **file note**. Settled from `Agents.RunFinished` and
  once right after starting (a quick run); paused by the daily budget → the run is cancelled
  and the review fails "paused because the daily agent budget is spent"; malformed output →
  failed with the reason.
- **API**: `POST /reviews/{id}/ai-review` (201; 409 while one runs or if the PR left, or with
  agents off), `GET /reviews/{id}/ai-review` (latest, 404 if none),
  `POST /reviews/{id}/ai-review:cancel`; queue items have `ai: {id, state, run_id, findings,
  risk, cost_usd, model, stale, error}`.
- **UI**: the queue's AI review column (*AI review* · *Running…* · "2 findings · risk
  medium" / "Opus · $0.84" · "For an older commit · Run again" · "Failed · Retry" with the
  reason on hover); opening one shows the details panel: the live log, *Open the run* and
  *Cancel* while it runs, then risk, summary, reason, commit, model, cost, checkout or diff
  only, findings grouped by file, *Run again*, *Open on GitHub*. The size moved under the PR
  title to make room.

![AI review, as built in S5.3](images/F4-ai-review-s5.3.png)

## Review workspace (S5.4, docs/plans/M5-S5.4-review-workspace.md)
- **Opens** from the queue (title, `Enter`), *Review next PR* and the dashboard (widget and
  Waiting for you) at `/reviews/{id}`. A PR no longer in the queue (or snoozed list) says
  "This PR is no longer waiting on your review." with *Back to the queue*.
- **Header**: ← (back), title, repo #, author, requested from you / @team, size, *Open on
  GitHub*, keys hint.
- **Files** (left): file name, its count of open findings, +/−; "not shown to the AI" under
  a file the AI didn't read (binary, too large, no patch).
- **Diff** (middle): unified, per file, GitHub's hunks only (no expand context); a binary
  file or one GitHub doesn't diff says "Binary or too large: no diff to show."; a file over
  1,500 changed lines starts collapsed with *Show diff*. A finding sits under its line
  (severity · category, line, message, suggested comment, *Dismiss* · *Edit* · *Accept as
  comment*); a file note at the top of its file ("line 90 isn't in the diff"). A handled
  finding shrinks to one line ("Accepted · major · security — …") with *Reopen*. Clicking a
  line number (the new side, or the old side on a removed line) or *Comment on file* opens
  my comment box there.
- **Draft comments**: saved on the server as I type (half a second after I stop): the first
  pause creates the draft, later ones edit it; a create still in flight sends what I typed
  next as an edit once it has its id. "Saving…" / "Saved as a draft" / "Couldn't save: try
  again". *Discard* deletes it. `Esc` in a box saves what's there and leaves the box.
  *Accept as comment* copies the suggested comment into a draft (on its line, or on the file
  for a file note); *Edit* does the same and puts the cursor in it. Discarding a draft that
  came from a finding reopens the finding; reopening an accepted finding discards its draft.
  Outcomes belong to that AI review (*Run again* starts fresh); drafts stay, and survive the
  PR leaving the queue and coming back.
- **Right panel**: description (collapsible), AI review (risk, summary, reason, commit ·
  model · cost · checkout or diff only, "n findings · 1 accepted · 1 dismissed", *Run again*
  or *AI review*), **Draft comments · n** (file:line, text; click scrolls to it; *Discard*),
  then the submit box (S5.5, below).
- **Keys**: `n` / `p` next / previous open finding (in file order, file notes first; the
  selected one is outlined), `a` accept it, `c` comment where it is, `]` / `[` next /
  previous file, `Esc` back to the queue. Keys do nothing while typing.
- **Status**: a request with drafts is `in_progress`, back to `pending` when none are left.
- **API**: `GET /reviews/{id}/diff` (`title, body, base, head, head_sha, files[]{path, status,
  additions, deletions, binary, shown_to_ai, hunks[]{header, lines[]{kind add|del|ctx, old,
  new, text}}}`, read from GitHub at the PR's head, not cached);
  `GET|POST /reviews/{id}/drafts` (`{file, line|null, side new|old, body}`, 201; blank or over
  10,000 characters → 422), `PATCH|DELETE /reviews/{id}/drafts/{draft_id}`;
  `POST /reviews/{id}/ai-review/findings/{finding_id}:accept` (→ `{draft, review}`) /
  `:dismiss` / `:reopen` (→ the review; 409 unless the review is done and, to accept or
  dismiss, the finding is open). Findings carry `outcome` and `draft_id`; the queue item's
  `ai` has `open_findings` and the item has `drafts`.

![Review workspace, as built in S5.4](images/F4-review-workspace-s5.4.png)

## Posting the review (S5.5, docs/plans/M5-S5.5-submit-review.md, SEC-NFR-16)
- **Ticks**: each draft comment has a tick, **none ticked** to start; ticks aren't saved (kept
  while the page is open). "Tick the comments to post; the rest stay drafts."
- **Submit box** (right panel, under the drafts): Comment · Approve · Request changes (Comment
  first), *Summary*, *Post review…* (`⌘Enter`). Off, with why: "Requesting changes needs a
  summary", "Write a summary or tick a comment".
- **Preview** (dialog *Post review*): "{Event} on {repo} #{n} · posted as @{login} · commit
  {sha}", the summary (or "No summary."), each ticked comment with `file:line` ("(removed)" on
  the old side) or "on the file", and "n drafts stay drafts". *Back* posts nothing; only its
  *Post review* button posts (no shortcut inside it).
- **Changed lines**: a comment written on an older commit is flagged when its line is gone
  from the diff ("the line is no longer in the diff") or the line's text changed ("the line
  changed since you wrote this"); a draft without its line's text (written before S5.5) is
  flagged whenever the head moved ("written on an older commit"); a file comment only when the
  file left the PR. Each flag offers *Show the line* (closes the preview and scrolls to it),
  *It still fits* (posted on the same line) and *Remove from this review* (stays a draft).
  *Post review* waits ("Check n comments on a changed line first").
- **Posting**: one GitHub review (`POST /repos/{o}/{r}/pulls/{n}/reviews`: `commit_id` = the
  preview's head, `event`, `body`, the line comments with `side` RIGHT / LEFT), then each file
  comment (`POST …/pulls/{n}/comments`, `subject_type: file`), on the same click, with gh's
  token (REST, like the reads). Posted drafts are deleted. The review refused → nothing is
  posted or deleted and the dialog shows GitHub's reason ("GitHub didn't take the review: …").
  A file comment refused after the review → the review stays, that comment stays a draft, and
  the banner says so.
- **After**: the PR leaves the queue at once (status commented / approved / changes
  requested); the queue shows "Review posted on {repo} #{n} with n comments. *View on GitHub*
  · n drafts stay for later" (*Dismiss*). A sync that still lists the answered request doesn't
  bring it back; a newer request (re-request) does. The activity log says "Reviewed
  goshippo/webhooks#701 · Approved · 3 comments".
- **API**: `POST /reviews/{id}/submission:preview` `{event, body, draft_ids}` →
  `{login, head_sha, event, body, comments[]{draft_id, file, line, side, body, flagged,
  reason}, kept}` (posts nothing); `POST /reviews/{id}/submission` `{event, body, draft_ids,
  head_sha, checked_ids}` → `{url, posted, kept, failed[]}`; 409 `HEAD_MOVED`,
  `UNCHECKED_COMMENTS`, `POST_FAILED`, or the PR left; 422 for the summary rules or a draft
  that's gone. `POST /reviews/{id}/drafts` takes `line_text`.

![Post review, as built in S5.5](images/F4-post-review-s5.5.png)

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
