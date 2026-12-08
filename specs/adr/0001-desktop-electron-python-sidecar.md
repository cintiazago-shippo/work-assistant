# ADR-0001: Electron desktop shell with a Python backend sidecar

- Status: Accepted
- Date: 2026-12-08

## Context
The app must be a desktop application (not a web app), with a React UI, and heavy use of
AI agents and MCP. Requested stack: Python, React, Electron, Postgres.

## Decision
- Electron hosts the React renderer and a thin main process (windows, tray, shortcuts,
  notifications, process supervision, auto-update).
- All business logic lives in a Python FastAPI backend spawned by Electron as a child
  process (sidecar) listening on `127.0.0.1` with a per-launch token.
- Packaged with PyInstaller and shipped inside the Electron bundle (`extraResources`).

## Consequences
+ Python ecosystem for agents (Claude Agent SDK, MCP SDK), data and NLP.
+ Backend is testable and runnable headless (also usable as MCP server by other tools).
+ Clear boundary renderer ↔ backend through a typed, generated API client.
− Two runtimes to package; larger bundle (~150–250 MB).
− Need process supervision and port/token handshake.

## Alternatives considered
- Node-only backend in Electron main: weaker agent/data ecosystem in requested stack.
- Tauri: smaller, but Electron was requested and has richer ecosystem.
- Web app: explicitly out of scope.
