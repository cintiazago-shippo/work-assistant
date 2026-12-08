# 00 — Vision & Scope

Status: Draft

## 1. Problem

A software engineer's day is fragmented across Jira, GitHub, Slack, incident tools, docs,
terminals and AI assistants. Context is lost when switching, AI agents run in scattered
terminals with no overview of their outcomes, and there is no single place to see
"what did I actually accomplish today and how do I do better tomorrow?"

## 2. Vision

**Work Assistant** is a desktop cockpit for a software engineer. It brings the day's work
into one place, lets the engineer delegate well-scoped work to AI agents, follows those
agents to concrete outcomes (PRs, docs, summaries), and closes the loop with a daily
performance review and goals.

> One window. Everything I work on. Agents doing the heavy lifting. A clear picture of my day.

## 3. Primary persona

**Cintia — Software Engineer.** Works on several services, handles incidents/bugs,
implements Jira tasks, reviews colleagues' PRs, and continuously studies new topics.
Uses Claude Code / agents heavily. Wants fewer context switches and measurable progress.

## 4. Goals

| ID | Goal | Measured by |
|----|------|-------------|
| G1 | Reduce context switching | Most frequent actions reachable in ≤ 2 clicks or 1 shortcut from the dashboard |
| G2 | Delegate work to agents safely | Agent runs started, observed and concluded from the app, with outcomes linked |
| G3 | Faster incident/bug analysis | Time from "incident opened" to "root-cause hypothesis" |
| G4 | Keep review queue healthy | Median time a review request waits on me |
| G5 | Continuous learning | Study subjects with generated summaries and notes |
| G6 | Self-improvement loop | Daily review completed; goals set and tracked for day/week/month |

## 5. Sections (scope)

1. **Dashboard** — the home screen with what is used most (F1).
2. **Incidents & Bugs** — analyze bugs/incidents with agents (F2).
3. **Tasks** — implement a task: plan, spawn agents, follow progress and outcomes (F3).
4. **Code Reviews** — review queue and AI-assisted reviews (F4).
5. **Study** — research a subject with agents; summaries of articles/posts/books (F5).
6. **Performance & Goals** — end-of-day review, suggestions, goals (F6).
7. **Todos** — simple, efficient daily todos (F7).

## 6. Non-goals (for v1)

- Not a web/SaaS app; no multi-user collaboration. Single user, local-first.
- Not a replacement for Jira/GitHub/Slack — it integrates with them (mainly via MCP).
- Not an IDE. Code is edited by agents in git worktrees or by the user in their own editor.
- No mobile app.
- No team/manager analytics. Performance data is private to the user.

## 7. Guiding principles

1. **Local-first & private.** Data lives in a local Postgres. Nothing leaves the machine
   except calls the user configured (LLM provider, MCP servers).
2. **Human in the loop.** Agents propose; the user approves anything that writes to
   external systems (push, PR, comment, ticket transition).
3. **Outcomes over activity.** Every agent run ends in a reviewable artifact.
4. **Extensible by design.** A new section = a new module that plugs into documented
   extension points, without touching existing modules (see 01-architecture).
5. **Keyboard-first, fast.** Command palette and shortcuts for everything common.

## 8. Success criteria for MVP (M1–M3 in roadmap)

- User can open the app on macOS, see the dashboard with todos, active tasks, review queue
  and today's goals.
- User can create a Task from a Jira key, start an implementation agent in a worktree,
  watch its log live, and get a draft PR linked to the task.
- User can close the day and receive a summary + 3 concrete suggestions for tomorrow.
