# README checklist (one pass per README)

- [ ] Status line names the milestones done and the one in progress
- [ ] Every section / module that exists is described; none that doesn't
- [ ] Shortcuts match `sections.json` / module `nav.shortcut` and the Electron main process
- [ ] Commands match `make help`; setup steps still work from a clean clone
- [ ] Settings / environment variables match `app/settings.py` (names, defaults)
- [ ] Layout trees match the folders (`ls`)
- [ ] First-run steps cover every integration that needs setup (Claude, MCP, GitHub, Atlassian…)
- [ ] Guardrails users should know (approvals, read-only access, the Jira rule) are stated
- [ ] Links resolve (specs, plans, ADRs, other READMEs)
- [ ] No slice history, TODOs or promises beyond one "next milestone" line
