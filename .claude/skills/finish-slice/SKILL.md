---
name: finish-slice
description: Finish a Work Assistant implementation slice - run make check, commit with the slice and requirement IDs, push the branch and open a draft PR using the repo template. Use when a slice from docs/plans/ is implemented and ready for review, or the user says "open the PR for this slice".
---

# Finish a slice

A slice is one row of a plan in `docs/plans/` (e.g. `S0.3` in `M0-foundation.md`).
One slice = one branch = one draft PR. Never push to `main`.

## 1. Check the branch
- Name: `<type>/s<milestone>.<n>-<short-kebab-title>`, e.g. `feat/s0.3-shared-kernel`.
  `<type>`: `feat` (new behavior), `chore` (tooling), `fix`, `refactor`, `docs`, `test`.
- Slices are stacked: branch from the previous slice's branch if it is not merged yet,
  otherwise from `main`.

## 2. Verify
```bash
make format
make check          # lint + types + architecture rules + all tests
```
- Integration tests need Postgres. If Docker is unavailable, start a local cluster:
  `bash .claude/skills/finish-slice/scripts/local-postgres.sh` and export the
  `WA_TEST_DATABASE_URL` it prints.
- Do not continue with failures. Fix them; never skip or weaken a test to pass.
- **Keep the specs current** (the user's standing rule): every decision you made that the spec
  didn't cover — behaviour, limits, defaults, error handling, UX details, settings, test
  tooling — goes into the relevant spec in this branch (feature spec, `specs/01`–`11`, an ADR
  for architecture; milestone decisions also in the plan's decisions table). If behavior
  differs from the spec, update the spec too. Before committing, re-read your "Decisions not
  in the spec" list and check each item is now in a spec.

## 3. Commit
Use `templates/commit-message.txt`: Conventional Commit subject (≤ 72 chars, imperative),
a short body of bullets, and the trailer lines `Slice:` and `Covers:` (requirement IDs, or
`-` for pure tooling). Commit as one or a few logical commits.

## 4. Push and open a draft PR
```bash
git push -u origin HEAD
gh pr create --draft --base <previous-slice-branch-or-main> \
  --title "<same as commit subject>" --body-file <filled templates/pr-body.md>
```
Fill `templates/pr-body.md` (it mirrors `.github/pull_request_template.md`); tick only the
boxes that are actually true. Base a stacked PR on the previous slice branch.

If `gh pr create` fails because GraphQL is unavailable (Claude cloud sessions), use REST:
```bash
gh api repos/cintiazago-shippo/work-assistant/pulls -f title="<title>" \
  -f head=<branch> -f base=<base> -F draft=true -F body=@<pr-body-file> --jq .html_url
```
Push with `git -c push.negotiate=true push -u origin <branch>` from a shallow clone.

## 5. Report
Tell the user: PR link, what the slice delivers, test results, and any decision you took
that the spec did not cover — and where in the specs you recorded it (ask instead of deciding
when it is not obvious).
Mark the slice done in the plan's table only after the PR is merged.

For stacked PRs, remind the user of the merge order: merge the bottom PR into `main`
and **delete its branch** before merging the next one. Deleting the branch is what makes
GitHub retarget the next PR to `main`. Otherwise the next PR merges into the old slice
branch and never reaches `main`. After each merge, check that the next PR's base is `main`.

Don't rely on the reminder alone; retarget yourself:
- **Before opening a stacked PR**, check the parent PR. If it is already merged, base the
  new PR on `main`.
- **Whenever you notice a parent PR was merged** (start of the next slice, CI checks),
  retarget its open child PRs right away:
  `gh api -X PATCH repos/<owner>/<repo>/pulls/<child> -f base=main`.
- **If a child was merged into a branch that had already been merged** (its commits are
  not in `main`: `git log origin/main..<branch>` is not empty), open the next PR against
  `main`. It carries the missing commits. Say so in the PR and to the user.
