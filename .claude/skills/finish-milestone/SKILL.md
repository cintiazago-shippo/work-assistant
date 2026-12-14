---
name: finish-milestone
description: Close a Work Assistant milestone after its last slice is merged - update the root README.md and every sub README to what the app does now, mark the milestone done in the roadmap and its plan, and open one docs PR. Use when the last slice of a milestone (M3, M4…) is merged, or the user says "close the milestone" / "update the READMEs".
---

# Finish a milestone

Standing rule (2026-12-14): **after every milestone, the main README and the sub READMEs are
updated.** One docs PR per milestone, after its last slice is merged. Process: `specs/10` §5.

## 1. Branch
From an up-to-date `main`: `docs/close-m<N>` (e.g. `docs/close-m3`).

## 2. Collect what changed (from the repo, not memory)
```bash
git log --merges --format='%ad %s' --date=short <previous close>..origin/main   # the milestone's PRs
cat docs/plans/M<N>-*.md                     # decisions and slices
ls backend/src/work_assistant/{modules,platform} desktop/src/modules
grep -n "Field(default" backend/src/work_assistant/app/settings.py     # WA_ settings
grep -E "^[a-zA-Z_-]+:.*##" Makefile          # commands
cat desktop/src/app/sections.json desktop/src/modules/*/index.tsx | grep -n "shortcut"
```

## 3. Update every README
Find them all: `git ls-files | grep -i readme`. For each, use the checklist in
`templates/readme-checklist.md`. Typical edits:

| README | What to bring up to date |
|--------|--------------------------|
| `README.md` | Status line (milestones done / in progress), "What works today" table (one row per section, with its shortcut), guardrails, first-run steps, layout, commands |
| `backend/README.md` | Layout (new modules / platform contexts), settings table (`WA_*`), CLI subcommands, test commands |
| `desktop/README.md` | Modules list, shortcuts, what the e2e smoke covers, layout |
| `specs/README.md` | Index rows for new specs, links (plans, ADRs) |
| `specs/adr/README.md` | New ADRs and their status |
| others (migrations, …) | Only if the milestone changed them |

Write what the app **does now** for someone opening the repo: no slice history, no
"will"/"soon" except one status line about the next milestone. Check every setting name,
default, shortcut and command against the code.

## 4. Mark it done
- `specs/12-roadmap.md`: Status column → `Done (<date>, PRs #a–#b)`; next milestone →
  `In progress` if its plan is approved.
- `docs/plans/M<N>-*.md`: `Status: **Done** (<date>, PRs #a–#b)`.

## 5. Verify and open the PR
```bash
make check                                    # docs-only, but keeps CI honest
git commit -m "docs: close M<N> — READMEs, roadmap and plan status"
```
Open a draft PR with `templates/pr-body.md`. Report to the user: PR link and the main
README changes in a few lines.
