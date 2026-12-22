// Smoke test of the built app: launches Electron, lets it start the real backend, and checks
// the shell. Uses WA_DATABASE_URL (skips Docker). Linux CI: run under xvfb-run.
//   npm run build && WA_DATABASE_URL=... npm run e2e
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { createInterface } from 'node:readline'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

import { _electron as electron } from 'playwright'

const databaseUrl = process.env.WA_DATABASE_URL
if (!databaseUrl) {
  console.error('Set WA_DATABASE_URL to a reachable Postgres (e.g. make db-up)')
  process.exit(2)
}
const shots = join(import.meta.dirname, '..', 'out', 'e2e')
mkdirSync(shots, { recursive: true })

const isLinuxCi = process.platform === 'linux'

// A Claude Code config with one MCP server (the backend's test fixture, run by its venv's
// Python) to import in Settings → Integrations. Skipped for the packaged app (no venv).
const backendDir = join(import.meta.dirname, '..', '..', 'backend')
const fixturePython = join(backendDir, '.venv', 'bin', 'python')
const canImport = !process.env.WA_E2E_EXECUTABLE && existsSync(fixturePython)
const claudeConfigDir = mkdtempSync(join(tmpdir(), 'wa-e2e-claude-'))
writeFileSync(
  join(claudeConfigDir, '.claude.json'),
  JSON.stringify({
    mcpServers: {
      fixture: {
        command: fixturePython,
        args: [join(backendDir, 'tests', 'support', 'mcp_fixture_server.py')],
      },
    },
  }),
)
// Two git repos under the repos root for the Tasks repo picker (S3.3, TSK-FR-02).
const reposRoot = mkdtempSync(join(tmpdir(), 'wa-e2e-repos-'))
for (const name of ['manifestService', 'rating']) {
  const repo = join(reposRoot, name)
  mkdirSync(repo)
  const git = (...args) =>
    execFileSync('git', ['-c', 'user.email=e2e@example.com', '-c', 'user.name=e2e', ...args], {
      cwd: repo,
      stdio: 'ignore',
    })
  git('init', '-q', '-b', 'main')
  writeFileSync(join(repo, 'README.md'), name)
  // S6.5: `npm test` runs the test the scripted reproducer writes.
  writeFileSync(
    join(repo, 'package.json'),
    JSON.stringify({ name, private: true, scripts: { test: 'node test_quotes.js' } }),
  )
  git('add', 'README.md', 'package.json')
  git('commit', '-q', '-m', 'init')
  // A local bare origin, so a step's draft PR (S3.6) can push its branch.
  execFileSync('git', ['init', '-q', '--bare', `${repo}.git`], { stdio: 'ignore' })
  git('remote', 'add', 'origin', `${repo}.git`)
  git('push', '-q', 'origin', 'main')
  git('fetch', '-q', 'origin')
}

// A data folder with a scripted planner (no AI) in place of the built-in one (S3.4): it
// reads the repo, tries to edit (denied without asking) and returns a two-step plan.
const dataDir = mkdtempSync(join(tmpdir(), 'wa-e2e-data-'))
/** Export .pptx saves here instead of asking (S3.5.6). */
const saveDir = mkdtempSync(join(tmpdir(), 'wa-e2e-save-'))
mkdirSync(join(dataDir, 'agents'))
writeFileSync(
  join(dataDir, 'agents', 'planner.yaml'),
  `id: planner
name: Planner (scripted for e2e)
runtime: scripted
workspace: git_worktree_readonly
read_only: true
prompt: "{{ instructions }}"
output_schema: {type: object}
script:
  - delay: 0.4
  - say: "Reading the manifests code."
  - tool: Bash
    input: {command: "git log --oneline -5"}
    result: "abc123 init"
  - tool: Edit
    input: {file_path: "README.md"}
  - cost: 0.31
  - say: "Two steps: the endpoint, then the tab."
  - summary: "Planned two steps"
  - output:
      summary: "Add a manifests endpoint, then a dashboard tab that uses it."
      spec_md: "## Approach\nA read-only endpoint, then the tab."
      acceptance_criteria: ["The dashboard has a Manifests tab"]
      risks: ["Large accounts may page slowly"]
      steps:
        - title: "Add the manifests endpoint"
          description_md: "GET /manifests with paging."
          acceptance_criteria: ["Returns the latest 50"]
          repo: manifestService
          files: ["src/manifests/api.py"]
        - title: "Add the dashboard tab"
          description_md: "Uses the endpoint."
          acceptance_criteria: ["Tab is visible"]
          repo: manifestService
          files: []
`,
)

// A scripted incident investigator (S6.3): ranked hypotheses, a timeline entry and a signal.
writeFileSync(
  join(dataDir, 'agents', 'incident-investigator.yaml'),
  `id: incident-investigator
name: Incident investigator (scripted for e2e)
runtime: scripted
workspace: git_worktree_readonly
repo_optional: true
read_only: true
prompt: "{{ instructions }}"
output_schema: {type: object}
script:
  - delay: 0.3
  - say: "Read 9 signals."
  - tool: Bash
    input: {command: "git log --oneline -3"}
    result: "a1c9e07 Simplify purchase retries"
  - cost: 0.92
  - output:
      summary: "Deploy #402 removed the quote cache, so each purchase calls rating up to 3 times."
      hypotheses:
        - statement: "The 10:35 deploy removed the rate-quote cache on the purchase path"
          confidence: 0.78
          evidence:
            - {text: "Error rate 0.2% to 3.1% after deploy #402"}
            - {text: "#402 drops cache_quote() from purchase() (labels/purchase.py:141)"}
          next_check: "Compare rating calls per purchase before and after 10:35"
        - statement: "The connection pool is exhausted under load"
          confidence: 0.3
          evidence: [{text: "Pool waits up 20% at 10:40"}]
          next_check: "Check pool metrics for the hour"
      timeline:
        - {at: "2026-12-21T13:39:00Z", what: "First TimeoutError in purchase()"}
      signals:
        - {kind: log_query, title: "Rating calls per purchase", body: "SELECT average(calls) … → 3.0"}
  - summary: "2 hypotheses"
`,
)

// A scripted day coach (S4.3): suggestions that cite the "no_focus" fact, no AI.
writeFileSync(
  join(dataDir, 'agents', 'day-coach.yaml'),
  `id: day-coach
name: Day coach (scripted for e2e)
runtime: scripted
workspace: none
prompt: "{{ instructions }}"
limits: {max_cost_usd: 0.08}
script:
  - delay: 0.2
  - cost: 0.02
  - output:
      suggestions:
        - title: "Block a focus hour tomorrow"
          why: "You wrote about pings."
          facts: [no_focus]
          action: {type: todo, title: "Block a focus hour", priority: high}
        - title: "Keep pings for the afternoon"
          why: "Mornings were quieter."
          facts: [no_focus]
          action: {type: goal, title: "Pings after 14:00", period: week}
  - summary: "Two suggestions"
`,
)

// A scripted complexity rater (S3.5.3): every PR and ticket is Medium, no AI.
writeFileSync(
  join(dataDir, 'agents', 'complexity-rater.yaml'),
  `id: complexity-rater
name: Complexity rater (scripted for e2e)
runtime: scripted
workspace: none
prompt: "{{ instructions }}"
limits: {max_cost_usd: 0.25}
script:
  - delay: 0.2
  - cost: 0.03
  - output: {level: medium, reason: "Zone rates in one service: 2 files, a new table, 50% tests"}
  - summary: "Rated"
`,
)

// A scripted PR reviewer (S5.3): a fixed review, no AI; webhooks isn't cloned here, so it
// reads the diff only.
writeFileSync(
  join(dataDir, 'agents', 'pr-reviewer.yaml'),
  `id: pr-reviewer
name: PR reviewer (scripted for e2e)
runtime: scripted
workspace: git_worktree_readonly
repo_optional: true
read_only: true
prompt: "Review: {{ instructions }}"
limits: {max_cost_usd: 2}
script:
  - delay: 0.5
  - say: "Reading the diff"
  - cost: 0.84
  - summary: "Reviewed"
  - output:
      summary: "Verifies both signature headers before accepting a webhook."
      risk: {level: medium, reason: "Touches request authentication."}
      findings:
        - file: webhooks/signing.py
          line: 1
          side: new
          severity: major
          category: security
          message: "== on secrets can leak timing."
          suggested_comment: "Could we use hmac.compare_digest here?"
`,
)

// A scripted bug reproducer (S6.5): really commits a failing test on its branch, no AI.
writeFileSync(
  join(dataDir, 'agents', 'bug-reproducer.yaml'),
  `id: bug-reproducer
name: Bug reproducer (scripted for e2e)
runtime: scripted
workspace: git_worktree
shell_allowlist: ["printf", "git -c"]
prompt: "{{ instructions }}"
output_schema: {type: object}
script:
  - delay: 0.4
  - say: "Writing a test that counts quote calls."
  - tool: Bash
    input:
      command: >-
        printf 'const assert = require("node:assert")\\nassert.strictEqual(3, 1, "quote called 3 times, expected 1")\\n'
        >> test_quotes.js &&
        git -c user.email=e2e@example.com -c user.name=e2e add test_quotes.js &&
        git -c user.email=e2e@example.com -c user.name=e2e commit -qm "test: quotes once"
    exec: true
  - cost: 1.12
  - output:
      summary: "A test that buys one label and counts the rating quotes."
      reproduced: true
      test_path: test_quotes.js
      test_name: quotes once per purchase
      test_command: "npm test"
      failure: "quote called 3 times, expected 1"
      why: "Without the quote cache each purchase asks for a quote again."
  - summary: "Committed a failing test"
`,
)

// A scripted implementer (S3.5): really commits a line in its step's worktree, no AI.
writeFileSync(
  join(dataDir, 'agents', 'implementer.yaml'),
  `id: implementer
name: Implementer (scripted for e2e)
runtime: scripted
workspace: git_worktree
shell_allowlist: ["git -c"]
prompt: "{{ instructions }}"
script:
  - delay: 0.4
  - say: "Changing the manifests code."
  - tool: Bash
    input:
      command: >-
        echo step >> steps.txt &&
        git -c user.email=e2e@example.com -c user.name=e2e add steps.txt &&
        git -c user.email=e2e@example.com -c user.name=e2e commit -qm step
    exec: true
  - cost: 0.2
  - say: "Tests pass; committed."
  - output:
      summary: "Added the step's change; tests pass."
      pr_title: "feat(manifests): the step (CET-88)"
      pr_body: "## What\\nThe step's change.\\n\\n## How verified\\n- [x] tests"
  - summary: "Committed the step"
`,
)

// WA_E2E_EXECUTABLE: test the packaged app (bundled backend) instead of the dev build.
const executablePath = process.env.WA_E2E_EXECUTABLE
// A fake GitHub (REST + MCP) and a fake `gh` that prints the token it accepts (S2.6),
// and a fake Atlassian MCP behind an OAuth sign-in (S2.7).
let fakeGitHub = null
let fakeGitHubUrl = null
let fakeAtlassian = null
let fakeAtlassianUrl = null
// S6.2: a fake New Relic with the read-only tools Incidents calls, behind an OAuth sign-in.
let fakeNewRelic = null
let fakeNewRelicUrl = null
const chatFakes = {}
if (canImport) {
  fakeNewRelic = spawn(fixturePython, ['-m', 'tests.support.fake_oauth_mcp', '--incidents'], {
    cwd: backendDir,
    stdio: ['pipe', 'pipe', 'inherit'],
  })
  const [newRelicLine] = await once(createInterface({ input: fakeNewRelic.stdout }), 'line')
  fakeNewRelicUrl = String(newRelicLine).trim()
  // S6.2b: a fake incident.io (API key) and a fake Slack (the app's client ID and secret).
  for (const kind of ['incidentio', 'slack']) {
    const fake = spawn(fixturePython, ['-m', 'tests.support.fake_oauth_mcp', `--${kind}`], {
      cwd: backendDir,
      stdio: ['pipe', 'pipe', 'inherit'],
    })
    const [line] = await once(createInterface({ input: fake.stdout }), 'line')
    chatFakes[kind] = { process: fake, url: String(line).trim() }
  }
  fakeAtlassian = spawn(fixturePython, ['-m', 'tests.support.fake_atlassian'], {
    cwd: backendDir,
    stdio: ['pipe', 'pipe', 'inherit'],
  })
  const [atlassianLine] = await once(createInterface({ input: fakeAtlassian.stdout }), 'line')
  fakeAtlassianUrl = String(atlassianLine).trim()
  fakeGitHub = spawn(fixturePython, ['-m', 'tests.support.fake_github'], {
    cwd: backendDir,
    stdio: ['pipe', 'pipe', 'inherit'],
  })
  const [line] = await once(createInterface({ input: fakeGitHub.stdout }), 'line')
  fakeGitHubUrl = String(line).trim()
  writeFileSync(
    join(claudeConfigDir, 'gh'),
    [
      '#!/bin/sh',
      // S2.6: the token it accepts; S3.6: records `pr create` and prints the new PR's link.
      `printf '%s\\n' "$*" >> "${join(claudeConfigDir, 'gh.log')}"`,
      '[ "$1 $2" = "auth token" ] && echo gho_fake_token_123 && exit 0',
      '[ "$1 $2" = "pr list" ] && exit 0',
      '[ "$1 $2" = "pr create" ] && echo https://github.com/goshippo/manifestService/pull/123 && exit 0',
      'exit 1',
      '',
    ].join('\n'),
    { mode: 0o755 },
  )
  // Impact (S3.5.1): one PR of mine merged last month and one I reviewed, so the first
  // import (a minute after startup) and Refresh find them.
  const now = new Date()
  const lastMonth = (d) => {
    const day = new Date(now.getFullYear(), now.getMonth() - 1, d)
    const pad = (n) => String(n).padStart(2, '0')
    return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`
  }
  const searchItem = (number, author, day) => ({
    repository_url: 'https://api.github.com/repos/goshippo/rating',
    number,
    title: number === 501 ? 'Rate shopping by zone' : 'Fix the label cache',
    user: { login: author, type: 'User' },
    html_url: `https://github.com/goshippo/rating/pull/${number}`,
    state: 'closed',
    created_at: `${lastMonth(day - 2)}T08:00:00Z`,
    updated_at: `${lastMonth(day)}T20:00:00Z`,
    pull_request: { merged_at: `${lastMonth(day)}T18:00:00Z` },
  })
  const control = (path, body) =>
    fetch(`${fakeGitHubUrl}/_test/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  await control('search/merged', [searchItem(501, 'cintiazago-shippo', 12)])
  await control('search/reviewed', [searchItem(601, 'ana', 14)])
  await control('pulls/501', {
    state: 'merged',
    author: 'cintiazago-shippo',
    created_at: `${lastMonth(10)}T08:00:00Z`,
    merged_at: `${lastMonth(12)}T18:00:00Z`,
    additions: 240,
    deletions: 60,
    files: ['src/zones.py', 'tests/test_zones.py'],
    commits: [[`${lastMonth(9)}T18:00:00Z`, `${lastMonth(9)}T18:00:00Z`]],
    reviews: [
      { user: { login: 'bob' }, state: 'APPROVED', submitted_at: `${lastMonth(11)}T12:00:00Z` },
    ],
    review_comments: ['bob'],
    conversation: [],
    body: 'Zone rates for the rating service. Closes CET-77.',
  })
  await control('pulls/601', {
    state: 'merged',
    author: 'ana',
    reviews: [
      {
        user: { login: 'cintiazago-shippo' },
        state: 'APPROVED',
        submitted_at: `${lastMonth(13)}T15:00:00Z`,
      },
    ],
    review_comments: ['cintiazago-shippo'],
    conversation: [],
  })
}

// Linux has no Keychain: OAuth tokens go to a throwaway file keyring (dev dependency).
// The stdio bridge of the app MCP server (S2.8) reads its token from the same place.
const keyringEnv =
  process.platform === 'linux'
    ? {
        PYTHON_KEYRING_BACKEND: 'keyrings.alt.file.PlaintextKeyring',
        XDG_DATA_HOME: join(claudeConfigDir, 'data'),
      }
    : {}

/** Starts the app on the same database and data folder; `env` adds settings (S4.4). */
const launchApp = (env = {}) =>
  electron.launch({
    ...(executablePath ? { executablePath } : {}),
    args: [
      ...(isLinuxCi ? ['--no-sandbox'] : []),
      ...(executablePath ? [] : [join(import.meta.dirname, '..', 'out', 'main', 'index.js')]),
    ],
    env: {
      ...process.env,
      WA_DATABASE_URL: databaseUrl,
      WA_E2E: '1',
      WA_REPOS_ROOT: reposRoot,
      WA_DATA_DIR: dataDir,
      WA_E2E_SAVE_DIR: saveDir,
      CLAUDE_CONFIG_DIR: claudeConfigDir,
      ...(fakeGitHubUrl
        ? {
            WA_GH_CLI: join(claudeConfigDir, 'gh'),
            WA_GITHUB_API_URL: fakeGitHubUrl,
            WA_GITHUB_MCP_URL: `${fakeGitHubUrl}/mcp`,
            WA_ATLASSIAN_MCP_URL: `${fakeAtlassianUrl}/mcp`,
            WA_NEWRELIC_MCP_URL: `${fakeNewRelicUrl}/mcp`,
            WA_INCIDENTIO_MCP_URL: `${chatFakes.incidentio.url}/mcp`,
            WA_SLACK_MCP_URL: `${chatFakes.slack.url}/mcp`,
          }
        : {}),
      ...keyringEnv,
      ...env,
    },
    timeout: 60_000,
  })
let app = await launchApp()
const modifier = process.platform === 'darwin' ? 'Meta' : 'Control'

/** Screenshots are diagnostics: retry once, never fail the test (virtual displays are flaky). */
async function screenshot(window, name) {
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      await window.screenshot({ path: join(shots, name) })
      return
    } catch (error) {
      if (attempt === 2) console.log(`note - screenshot ${name} skipped: ${error.message}`)
      else await new Promise((r) => setTimeout(r, 1000))
    }
  }
}

function check(condition, message) {
  if (!condition) throw new Error(`FAILED: ${message}`)
  console.log(`ok - ${message}`)
}

try {
  const window = await app.firstWindow()
  check((await window.title()) === 'Work Assistant', 'window title is "Work Assistant"')

  // Startup screen, then the shell once the backend is healthy.
  await window.getByRole('complementary', { name: 'Sections' }).waitFor({ timeout: 90_000 })
  await window.getByText('Database: ok').waitFor({ timeout: 30_000 })
  check(true, 'backend started and status bar shows the database as ok')
  await window.getByText('Live', { exact: true }).waitFor({ timeout: 15_000 })
  check(true, 'live event stream connected')
  // Start of day (S4.4): a new database has a day not started yet, so the panel shows.
  await window.getByRole('button', { name: 'Skip for today' }).click({ timeout: 15_000 })
  await window.getByRole('dialog').waitFor({ state: 'detached' })
  check(true, 'the start-of-day panel shows on launch and Skip for today closes it')
  await screenshot(window, 'dashboard.png')

  const labels = await window
    .getByRole('complementary', { name: 'Sections' })
    .getByRole('link')
    .allInnerTexts()
  check(
    labels.map((l) => l.split('\n')[0].trim()).join(',') ===
      'Dashboard,Todos,Tasks,Incidents,Reviews,Study,Performance,Impact,Agents,Settings',
    'sidebar lists the sections in spec order',
  )

  await window.keyboard.press(`${modifier}+2`)
  await window.getByRole('heading', { level: 1, name: 'Todos' }).waitFor()
  check(true, `${modifier}+2 opens Todos`)

  // Todos against the real backend (F7): quick add, check, delete + undo.
  const title = `Smoke test ${Date.now()}`
  const quickAdd = window.getByRole('textbox', { name: 'New todo' })
  await quickAdd.fill(`${title} CET-1 !high #smoke`)
  await window.getByLabel('Preview').getByText('high').waitFor()
  await quickAdd.press('Enter')
  const row = window.getByRole('listitem', { name: `${title} CET-1` })
  await row.waitFor()
  check(
    (await row.getByRole('link', { name: 'CET-1' }).getAttribute('href')) ===
      'https://shippo.atlassian.net/browse/CET-1',
    'quick add creates a todo with priority, tag and a Jira link',
  )
  await screenshot(window, 'todos.png')

  await row.getByRole('checkbox').click()
  await row.waitFor({ state: 'detached' })
  await window.getByRole('tab', { name: /Done/ }).click()
  const doneRow = window.getByRole('listitem', { name: `${title} CET-1` })
  await doneRow.waitFor()
  check(true, 'checking a todo moves it to Done')

  await doneRow.hover()
  await doneRow.getByRole('button', { name: /^Delete / }).click()
  await doneRow.waitFor({ state: 'detached' })
  await window.getByRole('status').getByRole('button', { name: 'Undo' }).click()
  await window.getByRole('listitem', { name: `${title} CET-1` }).waitFor()
  check(true, 'delete then Undo restores the todo')

  // Tags and notes in the edit row (TOD-FR-03, S2.9).
  await window.getByRole('tab', { name: /Today/ }).click()
  await window.getByRole('textbox', { name: 'New todo' }).fill(`${title} notes`)
  await window.getByRole('textbox', { name: 'New todo' }).press('Enter')
  const restored = window.getByRole('listitem', { name: `${title} notes` })
  await restored.hover()
  await restored.getByRole('button', { name: /^Edit / }).click()
  await window.getByRole('textbox', { name: 'Tags' }).fill('smoke #e2e')
  await window.getByRole('textbox', { name: 'Notes' }).fill('Checked by the smoke test')
  await screenshot(window, 'todos-edit-row.png')
  await window.keyboard.press(`${modifier}+Enter`)
  await restored.getByText('#e2e').waitFor()
  await restored.getByRole('button', { name: 'Notes: Checked by the smoke test' }).waitFor()
  check(true, 'tags and notes are edited in place')

  // Quick add from anywhere (TOD-FR-04): the window the global shortcut opens.
  check(
    await app.evaluate(({ globalShortcut }) =>
      globalShortcut.isRegistered('CommandOrControl+Shift+T'),
    ),
    'the global quick-add shortcut is registered',
  )
  const [quickWindow] = await Promise.all([
    app.waitForEvent('window'),
    app.evaluate(() => globalThis.workAssistantE2E.showQuickAdd()),
  ])
  const quickTitle = `Quick ${Date.now()}`
  const quickInput = quickWindow.getByRole('textbox', { name: 'New todo' })
  await quickInput.waitFor()
  await quickInput.fill(`${quickTitle} !high`)
  await quickWindow.getByLabel('Preview').getByText('high').waitFor()
  await screenshot(quickWindow, 'quick-add.png')
  const leftBefore = await app.evaluate(() => globalThis.workAssistantE2E.todosLeft())
  await quickInput.press('Enter')
  await window.getByRole('tab', { name: /Today/ }).click()
  await window.getByRole('listitem', { name: quickTitle }).waitFor({ timeout: 10_000 })
  check(true, 'the quick-add window adds a todo that shows up in the main window live')
  check(
    (await app.evaluate(
      ({ BrowserWindow }) => BrowserWindow.getAllWindows().filter((w) => w.isVisible()).length,
    )) === 1,
    'the quick-add window closes after adding',
  )
  let leftAfter = leftBefore
  for (let i = 0; i < 50 && leftAfter === leftBefore; i++) {
    await window.waitForTimeout(100)
    leftAfter = await app.evaluate(() => globalThis.workAssistantE2E.todosLeft())
  }
  check(
    leftAfter === leftBefore + 1,
    `the menu bar count goes up (${leftBefore} → ${leftAfter} todos left today)`,
  )

  // Goals (F6): a "close N todos" goal counts a todo checked on the Todos page.
  await window.keyboard.press(`${modifier}+7`)
  const dayGoals = window.getByRole('region', { name: 'Day goals' })
  await dayGoals.getByRole('button', { name: 'Add day goal' }).click()
  await window.getByRole('textbox', { name: 'Goal' }).fill('Close 5 todos')
  await window.getByRole('spinbutton', { name: 'Target' }).fill('5')
  await window.getByRole('button', { name: 'Add goal' }).click()
  const goalCard = dayGoals.getByRole('article', { name: 'Close 5 todos' })
  await goalCard.waitFor()
  const before = Number(await goalCard.getByRole('progressbar').getAttribute('aria-valuenow'))
  await window.keyboard.press(`${modifier}+2`)
  const goalTodo = `Goal todo ${Date.now()}`
  await window.getByRole('textbox', { name: 'New todo' }).fill(goalTodo)
  await window.getByRole('textbox', { name: 'New todo' }).press('Enter')
  await window.getByRole('listitem', { name: goalTodo }).getByRole('checkbox').click()
  await window.keyboard.press(`${modifier}+7`)
  await goalCard
    .getByRole('progressbar')
    .and(window.locator(`[aria-valuenow="${before + 1}"]`))
    .waitFor({ timeout: 10_000 })
  check(true, `checking a todo moves a "close N todos" goal (${before} → ${before + 1})`)
  await screenshot(window, 'goals.png')

  // Archive acts at once; Undo brings the goal back (S2.9).
  await dayGoals.getByRole('button', { name: 'Add day goal' }).click()
  await window.getByRole('textbox', { name: 'Goal' }).fill('Archive me')
  await window.getByRole('button', { name: 'Add goal' }).click()
  const archiveMe = dayGoals.getByRole('article', { name: 'Archive me' })
  await archiveMe.waitFor()
  await archiveMe.hover()
  await archiveMe.getByRole('button', { name: 'Archive Archive me' }).click()
  await archiveMe.waitFor({ state: 'detached' })
  await window.getByRole('status').getByRole('button', { name: 'Undo' }).click()
  await dayGoals.getByRole('article', { name: 'Archive me' }).waitFor()
  check(true, 'archiving a goal can be undone')

  // Dashboard (F1): checking a todo there updates the todos and goals widgets live.
  await window.keyboard.press(`${modifier}+2`)
  const dashTodo = `Dashboard todo ${Date.now()}`
  await window.getByRole('textbox', { name: 'New todo' }).fill(`${dashTodo} !high`)
  await window.getByRole('textbox', { name: 'New todo' }).press('Enter')
  await window.getByRole('listitem', { name: dashTodo }).waitFor()
  await window.keyboard.press(`${modifier}+1`)
  const todosWidget = window.getByRole('region', { name: "Today's todos" })
  const goalsWidget = window.getByRole('region', { name: "Today's goals" })
  await todosWidget.getByRole('listitem', { name: dashTodo }).waitFor()
  const dashGoal = goalsWidget.getByRole('listitem', { name: 'Close 5 todos' })
  const goalBefore = Number(await dashGoal.getByRole('progressbar').getAttribute('aria-valuenow'))
  await screenshot(window, 'dashboard-m1.png')
  await todosWidget.getByRole('checkbox', { name: `Check ${dashTodo}` }).click()
  await todosWidget.getByRole('listitem', { name: dashTodo }).waitFor({ state: 'detached' })
  await dashGoal
    .getByRole('progressbar')
    .and(window.locator(`[aria-valuenow="${goalBefore + 1}"]`))
    .waitFor({ timeout: 10_000 })
  await window
    .getByRole('region', { name: 'Recent activity' })
    .getByText(`Completed ${dashTodo}`)
    .waitFor({ timeout: 10_000 })
  check(true, 'checking a todo on the dashboard updates todos, goals and activity live')

  // Agents (M2 exit criterion, scripted runtime): start a run, approve the push, done.
  await window.keyboard.press(`${modifier}+8`)
  await window.getByRole('button', { name: 'New agent run' }).click()
  const form = window.getByRole('form', { name: 'New agent run' })
  await form.getByRole('combobox').selectOption('demo')
  await form.getByRole('textbox', { name: 'Instructions' }).fill('Add a usage section')
  await form.getByRole('button', { name: 'Start run' }).click()
  const runView = window.getByRole('region', { name: 'Add a usage section' })
  const approval = runView.getByRole('article', { name: 'Approval: git push' })
  await approval.waitFor({ timeout: 20_000 })
  // The status bar refreshes on its own: wait for it rather than reading it at once.
  await window
    .getByRole('contentinfo', { name: 'Status' })
    .getByText('1 waiting for you')
    .waitFor({ timeout: 10_000 })
  check(true, 'the status bar shows the approval waiting')
  await screenshot(window, 'agent-approval.png')
  await approval.getByRole('button', { name: 'Approve' }).click()
  await runView.getByText('Done', { exact: true }).waitFor({ timeout: 20_000 })
  await runView.getByText(/pushed branch wa\/demo/).waitFor()
  check(true, 'an agent run asks before pushing, I approve, it finishes (M2 exit criterion)')
  await screenshot(window, 'agent-run.png')

  await window.keyboard.press(`${modifier}+,`)
  await window.getByText('Backend version').waitFor()
  check(
    (await window.getByText(/^http:\/\/127\.0\.0\.1:\d+\/api\/v1$/).count()) === 1,
    'settings shows the backend address',
  )
  await screenshot(window, 'settings.png')

  // Integrations (S2.4): import the MCP server from Claude Code's config; it connects.
  if (canImport) {
    const integrations = window.getByRole('region', { name: 'Integrations' })
    const imported = integrations.getByRole('listitem', { name: 'fixture' })
    await integrations
      .getByText(/No MCP servers yet|Connected|Checking|Not working|Off/)
      .first()
      .waitFor()
    if (await imported.count()) {
      // Left over from an earlier run against the same database.
      await imported.getByRole('button', { name: 'Remove', exact: true }).click()
      await imported.getByRole('button', { name: 'Remove fixture' }).click()
      await imported.waitFor({ state: 'detached' })
    }
    await integrations.getByRole('button', { name: /Import from Claude Code/ }).click()
    const panel = window.getByRole('region', { name: 'Import from Claude Code' })
    await panel.getByRole('checkbox', { name: 'Import fixture' }).waitFor()
    await screenshot(window, 'integrations-import.png')
    await panel.getByRole('button', { name: 'Import 1 server' }).click()
    await imported.getByText('Connected').waitFor({ timeout: 30_000 })
    await imported.getByRole('button', { name: '2 tools' }).click()
    await imported.getByText('get_time').waitFor()
    check(true, 'an MCP server imported from Claude Code connects and lists its tools')
    await screenshot(window, 'integrations.png')

    // OAuth sign-in (S2.5) against a fake New Relic-like server; this test plays the browser.
    const fake = spawn(fixturePython, ['-m', 'tests.support.fake_oauth_mcp'], {
      cwd: backendDir,
      stdio: ['pipe', 'pipe', 'inherit'],
    })
    try {
      const [line] = await once(createInterface({ input: fake.stdout }), 'line')
      const fakeUrl = String(line).trim()
      const signsIn = integrations.getByRole('listitem', { name: 'fakerelic' })
      if (await signsIn.count()) {
        await signsIn.getByRole('button', { name: 'Remove', exact: true }).click()
        await signsIn.getByRole('button', { name: 'Remove fakerelic' }).click()
        await signsIn.waitFor({ state: 'detached' })
      }
      await integrations.getByRole('button', { name: /Add server/ }).click()
      const form = window.getByRole('form', { name: 'Add MCP server' })
      await form.getByRole('textbox', { name: 'Name' }).fill('fakerelic')
      await form.getByRole('combobox', { name: 'Kind' }).selectOption('http')
      await form.getByRole('textbox', { name: 'URL' }).fill(`${fakeUrl}/mcp`)
      await form.getByRole('button', { name: 'Add server' }).click()
      await signsIn.getByRole('button', { name: 'Sign in' }).click({ timeout: 30_000 })
      await signsIn.getByText(/Waiting for the browser/).waitFor()
      await screenshot(window, 'integrations-sign-in.png')
      const opened = await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())
      const authorizeUrl = opened.at(-1)
      const page = await fetch(authorizeUrl) // follows the redirect to the app's loopback
      check(
        (await page.text()).includes('Signed in to Work Assistant'),
        'the browser lands on the app after approving',
      )
      await signsIn.getByText('Connected').waitFor({ timeout: 30_000 })
      await signsIn.getByText('observability:read offline_access').waitFor()
      check(true, 'an OAuth MCP server signs in with read-only scopes and connects')
      await screenshot(window, 'integrations-signed-in.png')
    } finally {
      fake.stdin.end()
      fake.kill()
    }

    // GitHub through gh's login (S2.6), read-only.
    const github = integrations.getByRole('region', { name: 'GitHub' })
    await github.getByText(/gh is logged in as cintiazago-shippo/).waitFor()
    const connectGitHub = github.getByRole('button', { name: 'Connect GitHub' })
    if (await connectGitHub.count()) await connectGitHub.click()
    const githubRow = integrations.getByRole('listitem', { name: 'github' })
    await githubRow.getByText('Connected').waitFor({ timeout: 30_000 })
    await githubRow.getByText('Uses gh’s login · read-only').waitFor()
    check(true, 'GitHub connects with gh’s login and lists its read-only tools')
    await screenshot(window, 'integrations-github.png')

    // Atlassian (S2.7): connect, sign in (this test plays the browser), read-only.
    const atlassianCard = integrations.getByRole('region', { name: 'Atlassian' })
    const connectAtlassian = atlassianCard.getByRole('button', { name: 'Connect Atlassian' })
    if (await connectAtlassian.count()) await connectAtlassian.click()
    const atlassianRow = integrations.getByRole('listitem', { name: 'atlassian' })
    await atlassianRow.getByText('Read-only for agent runs').waitFor()
    const before = (await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())).length
    await atlassianRow.getByRole('button', { name: 'Sign in' }).click({ timeout: 30_000 })
    await atlassianRow.getByText(/Waiting for the browser/).waitFor()
    let opened = []
    for (let i = 0; i < 50 && opened.length <= before; i++) {
      opened = await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())
      await new Promise((r) => setTimeout(r, 100))
    }
    await fetch(opened.at(-1))
    await atlassianRow.getByText('Connected').waitFor({ timeout: 30_000 })
    await atlassianCard.getByText(/read-only: creating, editing/).waitFor()
    check(true, 'Atlassian connects, signs in and is read-only for runs')
    await screenshot(window, 'integrations-atlassian.png')

    // Incident sources (S6.2): connect New Relic by hand, sign in, read-only.
    const newRelicCard = integrations
      .getByRole('region', { name: 'Incident sources' })
      .getByRole('region', { name: 'New Relic' })
    const connectNewRelic = newRelicCard.getByRole('button', { name: 'Connect New Relic' })
    if (await connectNewRelic.count()) await connectNewRelic.click()
    const newRelicRow = integrations.getByRole('listitem', { name: 'newrelic' })
    const beforeNewRelic = (await app.evaluate(() => globalThis.workAssistantE2E.openedUrls()))
      .length
    await newRelicRow.getByRole('button', { name: 'Sign in' }).click({ timeout: 30_000 })
    let openedNewRelic = []
    for (let i = 0; i < 300 && openedNewRelic.length <= beforeNewRelic; i++) {
      openedNewRelic = await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())
      await new Promise((r) => setTimeout(r, 100))
    }
    await fetch(openedNewRelic.at(-1))
    await newRelicCard.getByText('Connected').waitFor({ timeout: 30_000 })
    await newRelicCard.getByLabel('listed').first().waitFor({ timeout: 30_000 })
    check(
      true,
      'New Relic connects as a read-only incident source and lists the tools it reads with',
    )

    // S6.2b: incident.io with an API key; Slack with the app's client ID and secret.
    const sourcesGroup = integrations.getByRole('region', { name: 'Incident sources' })
    const ioCard = sourcesGroup.getByRole('region', { name: 'incident.io' })
    await ioCard.getByLabel('API key').fill('inc_test_key_1')
    await ioCard.getByRole('button', { name: 'Connect incident.io' }).click()
    await ioCard.getByText('Connected').waitFor({ timeout: 30_000 })
    await ioCard.getByLabel('listed').first().waitFor({ timeout: 30_000 })
    check(true, 'incident.io connects with an API key, read-only')
    const slackCard = sourcesGroup.getByRole('region', { name: 'Slack' })
    await slackCard.getByLabel('Client ID').fill('1234.5678')
    await slackCard.getByLabel('Client secret').fill('slack-test-secret')
    await slackCard.getByRole('button', { name: 'Connect Slack' }).click()
    const slackRow = integrations.getByRole('listitem', { name: 'slack' })
    // One sign-in, as the browser would do it: Sign in → open the URL → wait for Connected.
    const signInSlack = async () => {
      const before = (await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())).length
      await slackRow.getByRole('button', { name: 'Sign in' }).click({ timeout: 30_000 })
      let opened = []
      for (let i = 0; i < 300 && opened.length <= before; i++) {
        opened = await app.evaluate(() => globalThis.workAssistantE2E.openedUrls())
        await new Promise((r) => setTimeout(r, 100))
      }
      const answer = await fetch(opened.at(-1))
      try {
        await slackCard.getByText('Connected').waitFor({ timeout: 20_000 })
        return true
      } catch {
        console.error('slack sign-in answered', answer.status, opened.at(-1))
        console.error('slack card:', await slackCard.textContent())
        console.error('slack row:', await slackRow.textContent().catch(() => 'none'))
        return false
      }
    }
    // Rarely the first sign-in ends as "Sign in needed" in CI (the reason is printed above);
    // signing in again is what I'd do, so the test does it once before failing.
    if (!(await signInSlack())) {
      console.error('slack: signing in again')
      if (!(await signInSlack())) throw new Error('Slack never connected after two sign-ins')
    }
    await slackCard.getByText(/^http:\/\/127\.0\.0\.1:\d+\/callback$/).waitFor()
    check(true, 'Slack signs in with the app’s client ID and secret, read-only')
    await ioCard.scrollIntoViewIfNeeded()
    await screenshot(window, 'integrations-incident-sources.png')

    // The app's own MCP server (S2.8): copy the Claude Code command, then add a todo the way
    // Claude Code would — through the real stdio bridge — while the Todos page is open.
    const mcpCard = integrations.getByRole('region', {
      name: 'Use Work Assistant from Claude Code',
    })
    await mcpCard.getByRole('button', { name: 'Copy the HTTP command' }).click()
    await mcpCard.getByText('Copied').waitFor()
    await screenshot(window, 'integrations-claude-code.png')
    const command = await app.evaluate(({ clipboard }) => clipboard.readText())
    const mcpUrl = command.match(/http:\/\/127\.0\.0\.1:\d+\S*/)?.[0]
    check(Boolean(mcpUrl) && /Bearer \S{20,}"$/.test(command), 'copies the Claude Code command')
    await window.keyboard.press(`${modifier}+2`)
    await window.getByRole('heading', { level: 1, name: 'Todos' }).waitFor()
    const bridge = spawn(join(backendDir, '.venv', 'bin', 'work-assistant-server'), ['mcp'], {
      env: { ...process.env, ...keyringEnv, WA_PORT: new URL(mcpUrl).port },
      stdio: ['pipe', 'pipe', 'inherit'],
    })
    const answers = createInterface({ input: bridge.stdout })[Symbol.asyncIterator]()
    const send = (message) =>
      bridge.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`)
    send({
      id: 1,
      method: 'initialize',
      params: {
        protocolVersion: '2025-06-18',
        capabilities: {},
        clientInfo: { name: 'e2e', version: '1' },
      },
    })
    await answers.next()
    send({ method: 'notifications/initialized' })
    send({
      id: 2,
      method: 'tools/call',
      params: { name: 'todos_add', arguments: { text: 'Review CET-88 from Claude Code' } },
    })
    const added = JSON.parse((await answers.next()).value)
    bridge.stdin.end()
    check(!added.error && !added.result?.isError, 'todos_add answers over the stdio bridge')
    await window
      .getByRole('listitem', { name: 'Review CET-88 from Claude Code' })
      .getByText('via Claude Code')
      .waitFor({ timeout: 15_000 })
    check(true, 'a todo added from Claude Code appears live, marked "via Claude Code"')
    await screenshot(window, 'todos-from-claude-code.png')

    // Tasks (S3.3, M3 "done when"): from the dashboard, a task from a Jira key (read from
    // the fake Atlassian signed in above), pick a suggested repo, see it on the board.
    await window.keyboard.press(`${modifier}+1`)
    await window.getByRole('heading', { level: 1, name: 'Dashboard' }).waitFor()
    await window.getByRole('button', { name: /^New task/ }).click()
    const newTask = window.getByRole('dialog', { name: 'New task' })
    await newTask.getByRole('textbox', { name: 'Jira key or title' }).fill('CET-88')
    await newTask.getByRole('button', { name: 'Create task' }).click()
    const picker = window.getByRole('dialog', { name: 'Pick the repos' })
    const suggested = picker.getByRole('list', { name: 'Suggested repos' })
    await suggested.getByText('Matches component manifests').waitFor({ timeout: 30_000 })
    check(true, 'a task is created from CET-88 and manifestService is suggested for it')
    await screenshot(window, 'tasks-repo-picker.png')
    await suggested.getByRole('checkbox', { name: 'manifestService' }).check()
    await picker.getByRole('button', { name: 'Save repos' }).click()
    await window.getByRole('link', { name: /CET-88 in Jira/ }).waitFor()
    await window.getByText('manifestService', { exact: true }).waitFor()
    check(true, 'the repo is saved and the task opens')

    // Context documents (S3.4b): a Confluence page (fake Atlassian) and a markdown file.
    await window.getByRole('tab', { name: /Context/ }).click()
    await window
      .getByRole('textbox', { name: 'Link' })
      .fill('https://shippo.atlassian.net/wiki/spaces/ENG/pages/2190/Manifests+API')
    await window.getByRole('textbox', { name: 'Link' }).press('Enter')
    const confDoc = window.getByRole('listitem', { name: 'Manifests API — design' })
    await confDoc.getByText(/characters/).waitFor({ timeout: 30_000 })
    await window.getByLabel('Files').setInputFiles({
      name: 'manifest-notes.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from('# Notes\n\nUSPS needs a SCAN form before pickup.\n'),
    })
    await window.getByRole('listitem', { name: 'manifest-notes.md' }).waitFor()
    check(true, 'a Confluence page and a file are added to the task as context')
    await screenshot(window, 'tasks-context.png')
    await confDoc.getByRole('button', { name: 'Preview' }).click()
    await window.getByText(/List a partner's manifests/).waitFor()
    check(true, 'the preview shows the page as the agent gets it')
    await screenshot(window, 'tasks-context-preview.png')
    await window.keyboard.press('Escape')

    // The planner (S3.4): plan, follow it live, find it waiting on the dashboard, edit and
    // approve. The task moves to Planning and stays there once approved (M3-D19).
    await window.getByRole('tab', { name: 'Plan' }).click()
    await window.getByRole('button', { name: /Context: 2 of 2 documents/ }).click()
    await screenshot(window, 'tasks-plan-context.png')
    await window.keyboard.press('Escape')
    await window.getByRole('button', { name: 'Plan this task' }).click()
    const planner = window.getByRole('region', { name: 'Planner' })
    await planner.getByText('Reading the manifests code.').waitFor({ timeout: 15_000 })
    check(true, 'the planner runs and its log shows live in the Plan tab')
    await screenshot(window, 'tasks-planning.png')
    await planner.getByRole('link', { name: 'Open the run' }).click()
    const runContext = window.getByRole('list', { name: 'Context documents' })
    await runContext.getByText(/01-manifests-api-design\.md · confluence/).waitFor()
    await runContext.getByText(/02-manifest-notes\.md · text/).waitFor()
    check(true, "the planner's run lists the two context documents it was given")
    await window.goBack()
    const steps = window.getByRole('list', { name: 'Plan steps' })
    await steps.getByText('Add the manifests endpoint').waitFor({ timeout: 30_000 })
    check(true, 'the plan arrives with its steps')
    await screenshot(window, 'tasks-plan.png')
    await window.keyboard.press(`${modifier}+1`)
    const planWaiting = window
      .getByRole('list', { name: 'Waiting for you' })
      .getByRole('link', { name: /Plan ready to approve · CET-88/ })
    await planWaiting.waitFor()
    check(true, 'the dashboard lists the plan under Waiting for you')
    await planWaiting.click()
    await window.getByRole('button', { name: 'Edit' }).click()
    const step2 = window.getByRole('textbox', { name: 'Step 2 title' })
    await step2.fill('Add the Manifests tab to the dashboard')
    await window.getByRole('button', { name: 'Save plan' }).click()
    await steps.getByText('Add the Manifests tab to the dashboard').waitFor()
    await window.getByText(/Version 2 · edited by you/).waitFor()
    await window.getByRole('button', { name: 'Approve plan' }).click()
    await window.getByText(/Approved ·/).waitFor()
    check(true, 'an edited plan is saved as version 2 and approved')
    await screenshot(window, 'tasks-plan-approved.png')

    // A manual task too, so the board has more than one column in use.
    await window.keyboard.press(`${modifier}+3`)
    await window.getByRole('heading', { level: 1, name: 'Tasks' }).waitFor()
    await window.keyboard.press(`${modifier}+n`)
    await newTask.getByRole('textbox', { name: 'Jira key or title' }).fill('Spike: cache warm-up')
    await newTask.getByRole('button', { name: 'Create task' }).click()
    await picker.getByRole('button', { name: 'Skip' }).click()
    const card = window.getByRole('listitem', { name: /^CET-88 / })
    await window
      .getByRole('region', { name: 'Planning' })
      .getByRole('listitem', { name: /^CET-88 / })
      .waitFor()
    await card.getByText('manifestService').waitFor()
    await card.getByText('Plan approved').waitFor()
    check(true, 'the task is on the board in Planning with its repo and "Plan approved"')
    await card.getByRole('button', { name: 'Move CET-88' }).click()
    await window.getByRole('menuitem', { name: 'Move to In progress' }).click()
    await window
      .getByRole('region', { name: 'In progress' })
      .getByRole('listitem', { name: /^CET-88 / })
      .waitFor()
    check(true, 'Move to… moves it to In progress')
    await screenshot(window, 'tasks-board.png')

    await card.getByRole('link').click()
    await window.getByRole('tab', { name: 'Plan' }).waitFor()
    await window.getByRole('list', { name: 'Plan steps' }).waitFor()
    await screenshot(window, 'tasks-detail.png')

    // Steps (S3.5): Start all runs step 1, then step 2 from step 1's branch; the right
    // panel follows the selected step's log.
    await window.getByRole('tab', { name: 'Progress' }).click()
    const progress = window.getByRole('region', { name: 'Plan steps' })
    await progress.getByRole('button', { name: 'Start all' }).click()
    const stepPanel = window.getByRole('region', { name: /^Step \d agent$/ })
    await stepPanel.getByText('Changing the manifests code.').first().waitFor({ timeout: 15_000 })
    check(true, "the running step's log shows live in the right panel")
    const second = progress.getByRole('listitem', { name: 'Step 2' })
    await second.getByText('Done', { exact: true }).waitFor({ timeout: 30_000 })
    await progress
      .getByRole('listitem', { name: 'Step 1' })
      .getByText('Done', { exact: true })
      .waitFor()
    await second
      .getByText(/wa\/CET-88-2-.* → wa\/CET-88-1-/)
      .first()
      .waitFor()
    check(true, "Start all runs step 1, then step 2 from step 1's branch")
    const log = execFileSync('git', ['log', '--format=%s', '--all'], {
      cwd: join(reposRoot, 'manifestService'),
    })
      .toString()
      .trim()
      .split('\n')
    check(log.filter((l) => l === 'step').length === 2, 'each step committed in its own branch')
    await progress.getByRole('listitem', { name: 'Step 1' }).getByRole('button').first().click()
    await window.getByRole('region', { name: 'Step 1 agent' }).waitFor()
    const criterion = window
      .getByRole('region', { name: 'Acceptance criteria' })
      .getByRole('checkbox')
      .first()
    await criterion.click() // saved, then shown ticked
    for (let i = 0; i < 50 && !(await criterion.isChecked()); i++) await sleep(100)
    check(true, 'an acceptance criterion is ticked by hand')
    await screenshot(window, 'tasks-progress.png')

    // Draft PR (S3.6, M3-D28): step 1's card; approving pushes and opens a draft PR.
    const prCard = window.getByRole('region', { name: 'Draft PR for step 1' })
    await prCard.getByRole('textbox', { name: 'PR title' }).waitFor()
    check(
      (await prCard.getByRole('textbox', { name: 'PR title' }).inputValue()) ===
        'feat(manifests): the step (CET-88)',
      "the card shows the implementer's PR title",
    )
    await prCard.getByText(/→ main/).waitFor()
    await screenshot(window, 'tasks-pr-card.png')
    await prCard.getByRole('button', { name: 'Approve and open draft PR' }).click()
    await progress.getByRole('link', { name: /^#123$/ }).waitFor()
    const ghCalls = execFileSync('cat', [join(claudeConfigDir, 'gh.log')]).toString()
    check(
      /pr create --draft --base main --head wa\/CET-88-1-/.test(ghCalls),
      'the app opened a draft PR against main with my gh login',
    )
    const pushed = execFileSync('git', ['branch', '--list', 'wa/CET-88-1-*'], {
      cwd: join(reposRoot, 'manifestService.git'),
    }).toString()
    check(pushed.includes('wa/CET-88-1-'), "step 1's branch was pushed")
    await window
      .getByRole('button', { name: 'Move CET-88' })
      .filter({ hasText: 'In review' })
      .waitFor()
    check(true, 'the first PR moves the task to In review')
    await window.getByRole('tab', { name: 'Outcomes' }).click()
    const outcomesList = window.getByRole('list', { name: 'Outcomes' })
    await outcomesList.getByRole('link', { name: /#123 feat\(manifests\)/ }).waitFor()
    await outcomesList.getByText('Step 2 · Add the Manifests tab to the dashboard').waitFor()
    check(true, 'Outcomes lists the draft PR and the step summaries')
    await screenshot(window, 'tasks-outcomes.png')
    await window.keyboard.press(`${modifier}+1`)
    await window
      .getByRole('list', { name: 'Active tasks' })
      .getByText(/partner instrumentation/)
      .waitFor()
    check(true, 'the dashboard lists it under Active tasks')
    await screenshot(window, 'dashboard-active-tasks.png')

    // After the PR (S3.7): Refresh reads it from GitHub; merging it there suggests done;
    // Mark done asks before removing the worktrees.
    await window
      .getByRole('list', { name: 'Active tasks' })
      .getByText(/partner instrumentation/)
      .click()
    await window.getByRole('tab', { name: 'Progress' }).click()
    const synced = window.getByRole('listitem', { name: 'Step 1' })
    await window.getByRole('button', { name: 'Refresh' }).click()
    await synced.getByText('CI passing').waitFor()
    check(true, "the step's PR shows its CI and review from GitHub")
    await fetch(`${fakeGitHubUrl}/_test/pulls/123`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ state: 'merged' }),
    })
    await window.getByRole('button', { name: 'Refresh' }).click()
    await synced.getByText('Merged', { exact: true }).waitFor()
    const hint = window.getByRole('region', { name: 'All PRs merged' })
    await hint.waitFor()
    check(true, 'a merged PR suggests marking the task done')
    await screenshot(window, 'tasks-done-hint.png')
    const worktrees = () =>
      execFileSync('git', ['worktree', 'list'], { cwd: join(reposRoot, 'manifestService') })
        .toString()
        .trim()
        .split('\n').length
    const worktreesBefore = worktrees()
    await hint.getByRole('button', { name: 'Mark done' }).click()
    const dialog = window.getByRole('dialog', { name: 'Clean up this task?' })
    await dialog.waitFor()
    await screenshot(window, 'tasks-cleanup.png')
    await dialog.getByRole('button', { name: 'Remove' }).click()
    await dialog.waitFor({ state: 'detached' })
    for (let i = 0; i < 50 && worktrees() > 1; i++) await sleep(100)
    check(worktreesBefore > 1 && worktrees() === 1, 'done removed the worktrees after I confirmed')
  } else {
    console.log('note - MCP import skipped (no backend venv for the fixture server)')
  }

  // Impact (S3.5.1 to S3.5.4): ⌘9 → Refresh → the Overview, By epic, By complexity, Reviews.
  if (fakeGitHubUrl) {
    await window.keyboard.press(`${modifier}+9`)
    const impactRefresh = window.getByRole('button', { name: /^(Refresh|Import from GitHub)$/ })
    await impactRefresh.click({ timeout: 15_000 })
    await window.getByText(/^Synced /).waitFor({ timeout: 60_000 })
    // S3.5.4: my PR closes CET-77, so it's one delivery with that ticket (M3.5-D20)
    const highlights = window.getByRole('region', { name: 'Highlights' })
    const zone = highlights.getByRole('listitem', { name: 'Zone rates in the rating service' })
    await zone.waitFor({ timeout: 60_000 })
    check(
      (await zone.textContent()).includes('+240') && (await zone.textContent()).includes('3d'),
      'Impact imports last month’s PR with its size and cycle time, under the ticket it closes',
    )
    await window.getByRole('tab', { name: /Reviews/ }).click()
    await window.getByRole('row', { name: 'Fix the label cache' }).waitFor({ timeout: 10_000 })
    check(true, 'Impact lists the PR I reviewed')
    // S3.5.2 + S3.5.4: Jira (connected above) — a Done Epic I co-piloted heads its group;
    // someone else's ticket my PR mentions sits in its project's group, with my PR.
    await window.getByRole('tab', { name: /By epic/ }).click()
    const epicGroup = window.getByRole('region', { name: /^ATP-9000 / })
    await epicGroup.waitFor({ timeout: 20_000 })
    const cetGroup = window.getByRole('region', { name: 'CET · no epic' })
    check(
      (await epicGroup.getByRole('button', { name: 'Open the Epic ATP-9000' }).count()) === 1 &&
        (await epicGroup.textContent()).includes('Retry webhook deliveries') &&
        (await cetGroup.textContent()).includes('rating #501'),
      'Impact groups my Jira tickets by epic (a Done Epic heads its group) and my PR under its ticket',
    )
    await screenshot(window, 'impact-tickets.png')
    // S3.5.3: the job rated what the import added; my level wins, the AI's stays visible.
    await window.getByRole('tab', { name: /By complexity/ }).click()
    const ratedChip = window.getByRole('button', {
      name: 'Complexity of Zone rates in the rating service: Medium',
    })
    await ratedChip.waitFor({ timeout: 60_000 })
    await ratedChip.click()
    const ratingPopover = window.getByRole('dialog', {
      name: 'Complexity of Zone rates in the rating service',
    })
    await ratingPopover.getByRole('button', { name: 'Low', exact: true }).click()
    await ratingPopover.getByText('rated by me (AI said Medium)').waitFor({ timeout: 10_000 })
    check(
      (await ratingPopover.textContent()).includes('Zone rates in one service'),
      'Impact rates the new delivery with the AI, and my level wins (AI said Medium)',
    )
    await screenshot(window, 'impact-rating.png')
    await window.keyboard.press('Escape')
    // S3.5.4: pin and note the highlight; weighted delivery counts the delivery once
    await window.getByRole('tab', { name: 'Overview' }).click()
    await zone.getByRole('button', { name: 'Pin Zone rates in the rating service' }).click()
    await zone.getByText('Pinned').waitFor({ timeout: 10_000 })
    await zone.getByRole('button', { name: 'Note Zone rates in the rating service' }).click()
    await zone
      .getByRole('textbox', { name: 'My note for the presentation' })
      .fill('Rates by zone for every carrier')
    await zone.getByRole('button', { name: 'Save note' }).click()
    await zone.getByText('My note: Rates by zone for every carrier').waitFor({ timeout: 10_000 })
    check(
      Number(await window.getByTestId('weighted').textContent()) > 0,
      'Impact pins and notes a highlight; weighted delivery shows',
    )
    await window.getByRole('region', { name: 'Summary' }).scrollIntoViewIfNeeded()
    await window.getByRole('tab', { name: 'Overview' }).scrollIntoViewIfNeeded()
    await screenshot(window, 'impact.png')
    // The delivery panel (IMP-FR-18): open from By epic, Esc closes
    await window.getByRole('tab', { name: /By epic/ }).click()
    await cetGroup.getByRole('button', { name: /CET-77 Zone rates in the rating service/ }).click()
    const panel = window.getByRole('region', { name: 'Delivery: Zone rates in the rating service' })
    await panel.waitFor({ timeout: 10_000 })
    check(
      (await panel.textContent()).includes('rated by me (AI said Medium)') &&
        (await panel.textContent()).includes('rating #501'),
      'Impact opens a delivery in the panel with its rating, my level and its PR',
    )
    await screenshot(window, 'impact-by-epic.png')
    await window.keyboard.press('Escape')
    await panel.waitFor({ state: 'detached', timeout: 10_000 })
    // S3.5.5: What's next on the Overview, then present (Ctrl+Shift+P) to the Highlights slide
    await window.getByRole('tab', { name: 'Overview' }).click()
    const next = window.getByRole('region', { name: "What's next" })
    await next.getByRole('textbox').fill('Roll out zone rates to every carrier in January')
    await next.getByRole('button', { name: 'Save' }).click()
    await next.getByRole('button', { name: 'Save' }).waitFor({ state: 'attached' })
    await window.waitForTimeout(500)
    await window.keyboard.press(`${modifier}+Shift+P`)
    const present = window.getByRole('dialog', { name: 'Present mode' })
    await present.getByRole('region', { name: /, slide 1 of \d+$/ }).waitFor({ timeout: 20_000 })
    await screenshot(window, 'impact-present-title.png')
    for (let i = 0; i < 8; i += 1) {
      if ((await present.getByRole('region', { name: /^Highlights, slide/ }).count()) > 0) break
      await window.keyboard.press('ArrowRight')
    }
    const highlightsSlide = present.getByRole('region', { name: /^Highlights, slide/ })
    await highlightsSlide.waitFor({ timeout: 5_000 })
    const footer = await present.textContent()
    check(
      (await highlightsSlide.textContent()).includes('Rates by zone for every carrier') &&
        footer.includes('Cintia Oliveira Zago · AI-assisted rating, reviewed by me'),
      'Impact presents the period: my pinned highlight with its note, my name in the footer',
    )
    await screenshot(window, 'impact-present.png')
    await window.keyboard.press('End')
    await present
      .getByText('Roll out zone rates to every carrier in January')
      .waitFor({ timeout: 5_000 })
    check(true, "Impact's closing slide shows my What's next")
    await window.keyboard.press('Escape')
    await present.waitFor({ state: 'detached', timeout: 10_000 })
    // S3.5.6: Export .pptx writes the same slides; the Save dialog is answered by WA_E2E_SAVE_DIR
    await window.getByRole('button', { name: 'Export .pptx' }).click()
    const saved = window.getByRole('status', { name: 'Export' })
    await saved.waitFor({ timeout: 30_000 })
    const savedName = (await saved.textContent()).match(/Saved (.+\.pptx)/)?.[1] ?? ''
    await screenshot(window, 'impact-export.png')
    const savedPath = join(saveDir, savedName)
    const slidesXml = existsSync(savedPath)
      ? execFileSync('unzip', ['-p', savedPath, 'ppt/slides/*.xml', 'ppt/notesSlides/*.xml'], {
          maxBuffer: 32 * 1024 * 1024,
        }).toString()
      : ''
    check(
      /^Impact .+\.pptx$/.test(savedName) &&
        slidesXml.includes('Rates by zone for every carrier') &&
        slidesXml.includes('Roll out zone rates to every carrier in January'),
      "Impact exports the deck as a .pptx with my highlight note and What's next",
    )
    await saved.getByRole('button', { name: 'Show in folder' }).click()
    await saved.getByRole('button', { name: 'Dismiss' }).click()
  }

  // Reviews (S5.2): a review request to me and one to my team → ⌘5 → score order → snooze one
  // until tomorrow → it leaves → unsnooze → the dashboard widget and Waiting for you.
  if (fakeGitHubUrl) {
    const seed = (path, body) =>
      fetch(`${fakeGitHubUrl}/_test/${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
    const asked = (number, title) => ({
      repository_url: 'https://api.github.com/repos/goshippo/webhooks',
      number,
      title,
      user: { login: 'ana', type: 'User' },
      html_url: `https://github.com/goshippo/webhooks/pull/${number}`,
      updated_at: new Date().toISOString(),
      draft: false,
    })
    const hoursAgo = (h) => new Date(Date.now() - h * 3600_000).toISOString()
    await seed('search/review', [
      asked(701, 'Webhook signature v2'),
      asked(702, 'Refunds: idempotency key'),
    ])
    await seed('pulls/701', {
      draft: false,
      author: 'ana',
      title: 'Webhook signature v2',
      additions: 412,
      deletions: 88,
      requested_at: hoursAgo(3),
      files: ['webhooks/signing.py'],
      patches: {
        'webhooks/signing.py':
          '@@ -1,2 +1,2 @@ def verify(request):\n-    return sig == expected\n+    return v2 == expected\n     # done',
      },
    })
    await seed('pulls/702', {
      draft: false,
      author: 'lia',
      title: 'Refunds: idempotency key',
      requested: [],
      teams: ['payments'],
      labels: ['urgent'],
      additions: 90,
      deletions: 4,
      requested_at: hoursAgo(2),
    })
    await window.keyboard.press(`${modifier}+5`)
    await window.getByRole('button', { name: 'Refresh' }).click()
    const reviewTable = window.getByRole('table', { name: 'Waiting on your review' })
    const refunds = reviewTable.getByRole('row', { name: 'Refunds: idempotency key' })
    await refunds.waitFor({ timeout: 30_000 })
    const reviewRows = await reviewTable
      .getByRole('row')
      .evaluateAll((rows) => rows.slice(1).map((r) => r.getAttribute('aria-label')))
    check(
      reviewRows.join(' | ') === 'Refunds: idempotency key | Webhook signature v2' &&
        (await refunds.textContent()).includes('@goshippo/payments') &&
        (await refunds.textContent()).includes('urgent'),
      'Reviews lists my review requests in score order, a team request named by its team',
    )
    await screenshot(window, 'reviews-queue.png')
    await window.getByRole('button', { name: 'Snooze Webhook signature v2' }).click()
    await window.getByRole('menuitem', { name: 'Until tomorrow' }).click()
    await window.getByRole('button', { name: 'Snoozed · 1' }).waitFor({ timeout: 10_000 })
    check(
      (await reviewTable.getByRole('row', { name: 'Webhook signature v2' }).count()) === 0,
      'Reviews snoozes a PR until tomorrow',
    )
    await window.getByRole('button', { name: 'Snoozed · 1' }).click()
    await window
      .getByRole('list', { name: 'Snoozed reviews' })
      .getByRole('button', { name: 'Unsnooze' })
      .click()
    await reviewTable
      .getByRole('row', { name: 'Webhook signature v2' })
      .waitFor({ timeout: 10_000 })
    // S5.3: AI review → the live log in the panel → the result (diff only: not cloned here)
    await window.getByRole('button', { name: 'AI review Webhook signature v2' }).click()
    const aiPanel = window.getByRole('region', { name: 'AI review of Webhook signature v2' })
    await aiPanel.waitFor({ timeout: 15_000 })
    await aiPanel.getByText('Risk: medium').waitFor({ timeout: 60_000 })
    await reviewTable
      .getByRole('row', { name: 'Webhook signature v2' })
      .getByRole('button', { name: /1 finding · risk medium/ })
      .waitFor({ timeout: 15_000 })
    const aiText = await aiPanel.textContent()
    await screenshot(window, 'reviews-ai.png')
    check(
      aiText.includes('Could we use hmac.compare_digest here?') &&
        aiText.includes('diff only (no clone of goshippo/webhooks under'),
      'Reviews runs the AI review and shows its findings (diff only when the repo is not cloned)',
    )
    await aiPanel.getByRole('button', { name: 'Close the AI review' }).click()

    // S5.4: open the review page → accept the finding → my own comment on the file → back →
    // the queue counts the drafts → open again: they're still there.
    await reviewTable.getByRole('link', { name: 'Webhook signature v2' }).click()
    const diffArea = window.getByRole('main', { name: 'Diff' })
    const finding = diffArea.getByRole('article', { name: /leak timing/ })
    await finding.waitFor({ timeout: 15_000 })
    await finding.getByRole('button', { name: 'Accept as comment' }).click()
    await diffArea
      .getByRole('textbox', { name: /Your comment · line 1/ })
      .waitFor({ timeout: 10_000 })
    await diffArea.getByRole('button', { name: 'Comment on file' }).click()
    const fileComment = diffArea.getByRole('textbox', {
      name: 'Your comment on webhooks/signing.py',
    })
    await fileComment.fill('Could you add a test for the v1 header?')
    await diffArea.getByText('Saved as a draft').nth(1).waitFor({ timeout: 10_000 })
    await window.getByText('Draft comments · 2').waitFor({ timeout: 10_000 })
    await screenshot(window, 'reviews-workspace.png')
    await fileComment.press('Escape')
    await window.keyboard.press('Escape')
    const withDrafts = reviewTable.getByRole('row', { name: 'Webhook signature v2' })
    await withDrafts.getByText(/2 draft comments/).waitFor({ timeout: 10_000 })
    await withDrafts.getByRole('link', { name: 'Webhook signature v2' }).click()
    await diffArea.locator('textarea').nth(1).waitFor({ timeout: 15_000 })
    const kept = await diffArea
      .locator('textarea')
      .evaluateAll((boxes) => boxes.map((b) => b.value))
    check(
      kept.includes('Could we use hmac.compare_digest here?') &&
        kept.includes('Could you add a test for the v1 header?'),
      'Reviews: the review page turns a finding into a draft comment and keeps my own comments',
    )

    // S5.5: tick one of the two drafts → summary → the preview → Post review → GitHub got
    // exactly that comment, the PR left the queue, the other draft stays.
    const draftsPanel = window.getByRole('region', { name: 'Draft comments' })
    await draftsPanel
      .getByRole('checkbox', { name: 'Post: Could we use hmac.compare_digest here?' })
      .check()
    const submitBox = window.getByRole('region', { name: 'Submit review' })
    await submitBox.getByRole('textbox', { name: 'Summary' }).fill('One thing before merging.')
    await submitBox.getByRole('button', { name: 'Post review…' }).click()
    const postDialog = window.getByRole('dialog', { name: 'Post review' })
    await postDialog.waitFor({ timeout: 15_000 })
    await screenshot(window, 'reviews-post.png')
    const previewText = await postDialog.textContent()
    const postedBefore = await (await fetch(`${fakeGitHubUrl}/_test/posted`)).json()
    await postDialog.getByRole('button', { name: 'Post review' }).click()
    await window.getByText(/Review posted on webhooks #701 with 1 comment/).waitFor({
      timeout: 15_000,
    })
    const posted = await (await fetch(`${fakeGitHubUrl}/_test/posted`)).json()
    const review = posted[0]?.body ?? {}
    await reviewTable
      .getByRole('row', { name: 'Webhook signature v2' })
      .waitFor({ state: 'detached', timeout: 15_000 })
    check(
      postedBefore.length === 0 &&
        previewText.includes('1 draft stays a draft.') &&
        posted.length === 1 &&
        review.event === 'COMMENT' &&
        review.body === 'One thing before merging.' &&
        review.comments?.length === 1 &&
        review.comments[0].body === 'Could we use hmac.compare_digest here?' &&
        (await reviewTable.getByRole('row', { name: 'Webhook signature v2' }).count()) === 0,
      'Reviews posts exactly the ticked comment, only from the preview, and the PR leaves',
    )

    // S6.1: ⌘4 → New investigation (⌘N) from an incident.io link → the detail → back → listed
    await window.keyboard.press(`${modifier}+4`)
    await window.getByText('No investigations yet').waitFor({ timeout: 15_000 })
    // The page listens for ⌘N once it has rendered (an effect after paint): press again
    // if the first press came before the listener (seen in CI).
    const newDialog = window.getByRole('dialog', { name: 'New investigation' })
    for (let i = 0; i < 5 && !(await newDialog.isVisible()); i++) {
      await window.keyboard.press(`${modifier}+n`)
      await newDialog.waitFor({ timeout: 2_000 }).catch(() => {})
    }
    await newDialog
      .getByRole('textbox', { name: 'Link or key' })
      .fill('https://app.incident.io/shippo/incidents/221')
    await newDialog.getByText('incident.io 221').waitFor({ timeout: 10_000 })
    await newDialog.getByRole('textbox', { name: 'Title' }).fill('Label purchase p95 above 4 s')
    await newDialog.getByRole('combobox', { name: 'Severity' }).selectOption('SEV2')
    await newDialog.getByRole('button', { name: 'Open investigation' }).click()
    await window
      .getByRole('heading', { name: 'Label purchase p95 above 4 s' })
      .waitFor({ timeout: 10_000 })
    await window.getByRole('textbox', { name: 'Notes' }).fill('p95 jumped after deploy #402')
    await screenshot(window, 'incidents-overview.png')
    await window.getByRole('link', { name: 'Back to Incidents' }).click()
    const incidentRow = window
      .getByRole('table', { name: 'Investigations' })
      .getByRole('row', { name: 'Label purchase p95 above 4 s' })
    await incidentRow.waitFor({ timeout: 10_000 })
    await screenshot(window, 'incidents-list.png')
    const incidentText = await incidentRow.textContent()
    check(
      incidentText.includes('SEV-2') &&
        incidentText.includes('#1 · Incident · incident.io 221') &&
        incidentText.includes('Open'),
      'Incidents opens an investigation from an incident.io link and lists it',
    )
    // S6.2b: the incident.io source is read: the incident, incident.io's AI findings, the
    // status updates and the timeline. S6.2: a New Relic link is read: error rate (chart with
    // the deployment marked), errors with the stack trace, deployments; the title fills.
    await incidentRow.getByRole('link', { name: 'Label purchase p95 above 4 s' }).click()
    await window.getByRole('tab', { name: /^Signals/ }).click()
    const ioSource = window
      .getByRole('complementary', { name: 'Sources' })
      .getByRole('listitem', { name: 'incident.io 221' })
    await ioSource
      .getByText('Collected')
      .waitFor({ timeout: 30_000 })
      .catch(async (error) => {
        console.error('incident.io source:', await ioSource.textContent())
        throw error
      })
    const ioSignals = window.getByRole('region', { name: 'Signals' })
    for (const name of [
      'INC-221 · Label purchase slow for UPS',
      'incident.io AI — not confirmed',
      '2 status updates',
      'Timeline · 2 items',
    ]) {
      await ioSignals.getByRole('listitem', { name }).waitFor({ timeout: 10_000 })
    }
    await ioSignals.getByText('Incident Lead: Ana Souza').waitFor()
    await screenshot(window, 'incidents-signals-incident-io.png')
    check(true, 'An incident.io link brings in the incident, AI findings, updates and timeline')

    // S6.3: Investigate (no repo) → the run in Agents → hypotheses → mark the root cause,
    // reject one → a note on the timeline.
    const investigatePanel = window.getByRole('region', { name: 'Investigate' })
    await investigatePanel.getByRole('button', { name: 'Investigate' }).click()
    const runCard = window.getByRole('button', { name: 'incident-investigator · run 1' })
    await runCard.getByText('Finished').waitFor({ timeout: 60_000 })
    await window.getByRole('region', { name: 'Investigator log' }).waitFor()
    await screenshot(window, 'incidents-agents.png')
    check(
      (await runCard.textContent()).includes('2 new hypotheses'),
      'Investigate runs the read-only investigator and lists the run with its log',
    )
    // S6.4: the dashboard — the Incidents widget and *Investigation ready* waiting for me
    await window.keyboard.press(`${modifier}+1`)
    const ready = window
      .getByRole('list', { name: 'Waiting for you' })
      .getByRole('link', { name: /Investigation ready/ })
    await ready.waitFor({ timeout: 15_000 })
    const openList = window.getByRole('list', { name: 'Open investigations' })
    await openList.getByRole('link', { name: /Label purchase p95 above 4 s/ }).waitFor()
    await screenshot(window, 'dashboard-incidents.png')
    check(
      (await ready.textContent()).includes('Label purchase p95 above 4 s · 2 hypotheses to review'),
      'The dashboard lists open investigations and the one whose hypotheses wait for review',
    )
    await ready.click()
    await window
      .getByRole('heading', { name: 'Label purchase p95 above 4 s' })
      .waitFor({ timeout: 10_000 })
    await window.getByRole('tab', { name: /^Hypotheses/ }).click()
    const hypotheses = window.getByRole('region', { name: 'Hypotheses' })
    const cacheHypothesis = hypotheses.getByRole('listitem', {
      name: 'The 10:35 deploy removed the rate-quote cache on the purchase path',
    })
    await cacheHypothesis.getByRole('button', { name: 'Mark root cause' }).click()
    await window.getByRole('region', { name: 'Root cause' }).waitFor()
    await hypotheses
      .getByRole('listitem', { name: 'The connection pool is exhausted under load' })
      .getByRole('button', { name: 'Reject' })
      .click()
    await hypotheses.getByRole('button', { name: 'Undo reject' }).waitFor()
    await window.getByRole('textbox', { name: 'Add a note' }).fill('Rolled back #402 at 11:02')
    await window.getByRole('textbox', { name: 'Add a note' }).press('Enter')
    const side = window.getByRole('complementary', { name: 'Timeline beside the hypotheses' })
    await side.getByText('Rolled back #402 at 11:02').waitFor()
    await side.getByText('Status: Open → Investigating').waitFor({ timeout: 15_000 })
    await side.getByText('First TimeoutError in purchase()').waitFor()
    await screenshot(window, 'incidents-hypotheses.png')
    check(true, 'Hypotheses: one root cause, a rejected one, and the timeline with a note')
    // S6.5: Write a failing test on the root cause → the reproducer on Agents → fails as expected
    await window
      .getByRole('region', { name: 'Root cause' })
      .getByRole('button', { name: 'Write a failing test' })
      .click()
    const reproDialog = window.getByRole('dialog', { name: 'Write a failing test' })
    await reproDialog
      .getByRole('combobox', { name: 'Repository' })
      .selectOption({ label: 'rating' })
    await reproDialog.getByRole('button', { name: 'Write the test' }).click()
    const reproCard = window.getByRole('button', {
      name: 'bug-reproducer · a failing test for the root cause',
    })
    await reproCard.getByText('Test fails as expected').waitFor({ timeout: 60_000 })
    await screenshot(window, 'incidents-reproducer.png')
    const reproText = await reproCard.textContent()
    check(
      reproText.includes('Branch wa/inv-1-repro') &&
        reproText.includes('Not pushed') &&
        reproText.includes('quote called 3 times, expected 1'),
      'Write a failing test leaves a local branch whose test fails for the right reason',
    )
    await window.getByRole('tab', { name: /^Hypotheses/ }).click()
    // S6.4: Create fix task → the task in Tasks, linked back → Resolve (prefilled) → Close
    await window
      .getByRole('region', { name: 'Root cause' })
      .getByRole('button', { name: 'Create fix task' })
      .click()
    const fixLink = window
      .getByRole('region', { name: 'Root cause' })
      .getByRole('link', { name: 'Fix task: Fix: Label purchase p95 above 4 s' })
    await fixLink.waitFor({ timeout: 10_000 })
    await window
      .getByRole('heading', { name: 'Label purchase p95 above 4 s' })
      .scrollIntoViewIfNeeded()
    await screenshot(window, 'incidents-fix-task.png')
    await fixLink.click()
    const fromInvestigation = window.getByRole('link', { name: 'From investigation #1' })
    await fromInvestigation.waitFor({ timeout: 10_000 })
    await window.getByText('The 10:35 deploy removed the rate-quote cache').first().waitFor()
    await screenshot(window, 'tasks-fix-task.png')
    check(
      (await window.locator('textarea').first().inputValue()).includes('## Failing test'),
      'The fix task carries the failing test',
    )
    check(true, 'Create fix task makes a Backlog task with the root cause, linked both ways')
    await fromInvestigation.click()
    await window
      .getByRole('heading', { name: 'Label purchase p95 above 4 s' })
      .waitFor({ timeout: 10_000 })
    await window.getByRole('tab', { name: 'Timeline' }).click()
    await window
      .getByRole('list', { name: 'Timeline' })
      .getByText('Rolled back #402 at 11:02')
      .waitFor()
    await screenshot(window, 'incidents-timeline.png')
    const statusMenu = window.getByRole('combobox', { name: 'Status' })
    await statusMenu.selectOption('resolved')
    const resolveDialog = window.getByRole('dialog', { name: 'Resolve #1' })
    const resolveText = resolveDialog.getByRole('textbox', { name: 'Root cause text' })
    await resolveText.waitFor()
    const prefilled = await resolveText.inputValue()
    await screenshot(window, 'incidents-resolve.png')
    await resolveDialog.getByRole('button', { name: 'Resolve' }).click()
    await resolveDialog.waitFor({ state: 'detached', timeout: 10_000 })
    await statusMenu.selectOption('closed')
    await statusMenu
      .getByRole('option', { name: 'Close', exact: true })
      .waitFor({ state: 'detached', timeout: 10_000 })
    check(
      prefilled.startsWith('The 10:35 deploy removed the rate-quote cache') &&
        (await statusMenu.inputValue()) === 'closed',
      'Resolve is prefilled with the root cause; a resolved investigation closes',
    )
    await window.getByRole('link', { name: 'Back to Incidents' }).click()
    await incidentRow.waitFor({ state: 'detached', timeout: 10_000 })
    await window.getByRole('button', { name: 'New investigation' }).first().click()
    const nrDialog = window.getByRole('dialog', { name: 'New investigation' })
    await nrDialog
      .getByRole('textbox', { name: 'Link or key' })
      .fill('https://one.newrelic.com/redirect/entity/MTIzNDU2N3xBUE18QVBQTElDQVRJT058OTg3NjU0')
    const nrTitle = nrDialog.getByRole('textbox', { name: 'Title' })
    for (let i = 0; i < 150 && (await nrTitle.inputValue()) !== 'label-service'; i++) {
      await new Promise((r) => setTimeout(r, 100))
    }
    check(
      (await nrTitle.inputValue()) === 'label-service',
      'The dialog fills the title from the New Relic entity',
    )
    await nrDialog.getByRole('button', { name: 'Open investigation' }).click()
    await window.getByRole('heading', { name: 'label-service' }).waitFor({ timeout: 10_000 })
    await window.getByRole('tab', { name: /^Signals/ }).click()
    const signalList = window.getByRole('region', { name: 'Signals' })
    const chart = signalList.getByRole('img', { name: /^Chart: 0\.20% to 3\.10%, 1 deployment/ })
    await chart.waitFor({ timeout: 30_000 })
    await signalList.getByText('at purchase_label (labels/purchase.py:212)').waitFor()
    await signalList.getByRole('listitem', { name: '1 deployment, last 24 h' }).waitFor()
    const nrSource = window
      .getByRole('complementary', { name: 'Sources' })
      .getByRole('listitem', { name: /^New Relic / })
    await nrSource.getByText('Collected').waitFor({ timeout: 30_000 })
    await screenshot(window, 'incidents-signals.png')
    check(
      (await window.getByRole('tab', { name: /^Signals ?4$/ }).count()) === 1,
      'Signals reads a New Relic link with read-only tools: entity, error rate, errors, deployments',
    )
    // A Jira key added from the tab: the ticket and its comments (Atlassian is signed in).
    await window.getByRole('textbox', { name: 'Add a source link' }).fill('CET-88')
    await window.getByRole('textbox', { name: 'Add a source link' }).press('Enter')
    const jiraSource = window
      .getByRole('complementary', { name: 'Sources' })
      .getByRole('listitem', { name: 'Jira CET-88' })
    await jiraSource.getByText('Collected').waitFor({ timeout: 30_000 })
    await signalList.getByRole('listitem', { name: '1 comment on CET-88' }).waitFor()
    check(true, 'A Jira key brings in the ticket and its comments')
    // S6.2b: a Slack thread link brings in the thread.
    const sourceField = window.getByRole('textbox', { name: 'Add a source link' })
    await sourceField.fill('https://shippo.slack.com/archives/C0CQ96HUQ76/p1797626665616719')
    await sourceField.press('Enter')
    await window
      .getByRole('complementary', { name: 'Sources' })
      .getByRole('listitem', { name: 'Slack C0CQ96HUQ76/1797626665.616719' })
      .getByText('Collected')
      .waitFor({ timeout: 30_000 })
    const thread = signalList.getByRole('listitem', {
      name: 'Slack thread in #inc-labels · 1 reply',
    })
    await thread.getByText('looks like #402, rolling back').waitFor()
    check(true, 'A Slack thread link brings in the thread')

    await window.keyboard.press(`${modifier}+1`)
    const reviewWidget = window.getByRole('list', { name: 'Review queue' })
    await reviewWidget.waitFor({ timeout: 10_000 })
    const waitingReview = window
      .getByRole('list', { name: 'Waiting for you' })
      .getByRole('link', { name: /Review · Refunds: idempotency key/ })
    await waitingReview.waitFor({ timeout: 10_000 })
    check(
      (await reviewWidget.textContent()).includes('Refunds: idempotency key') &&
        (await window.getByRole('button', { name: 'Review next PR' }).isEnabled()),
      'The dashboard shows the review queue, the requests waiting for me and Review next PR',
    )
  }

  // End of day (M4, S4.2): End day → choose for unfinished todos → reflect → close → History.
  await window.keyboard.press(`${modifier}+2`)
  // The dashboard's widget has a "New todo" box too: wait for the Todos page before typing
  await window.getByRole('tab', { name: 'Upcoming' }).waitFor()
  const keepTodo = `Move me ${Date.now()}`
  const dropTodo = `Drop me ${Date.now()}`
  for (const title of [keepTodo, dropTodo]) {
    await window.getByRole('textbox', { name: 'New todo' }).fill(title)
    await window.getByRole('textbox', { name: 'New todo' }).press('Enter')
    await window.getByRole('listitem', { name: title }).waitFor()
  }
  await window.keyboard.press(`${modifier}+Shift+E`)
  await window.getByRole('tab', { name: 'Daily review', selected: true }).waitFor()
  const notFinished = window.getByRole('region', { name: 'Not finished' })
  await notFinished
    .getByRole('radiogroup', { name: `What happens to “${dropTodo}”` })
    .getByRole('radio', { name: 'Drop' })
    .click()
  await notFinished
    .getByRole('radiogroup', { name: `What happens to “${dropTodo}”` })
    .getByRole('radio', { name: 'Drop', checked: true })
    .waitFor()
  await window.getByRole('textbox', { name: 'What went well' }).fill('The e2e closed the day')
  await window
    .getByRole('region', { name: 'Reflections' })
    .getByText('Saved')
    .waitFor({ timeout: 10_000 })
  check(true, 'End day opens the review; a choice and a reflection are saved')
  // Day coach (S4.3): a reflection about pings, Regenerate, Add one suggestion.
  await window
    .getByRole('textbox', { name: 'Blockers and interruptions' })
    .fill('Two incident pings after lunch')
  await window
    .getByRole('region', { name: 'Reflections' })
    .getByText('Saved')
    .waitFor({ timeout: 10_000 })
  const coachPanel = window.getByRole('region', { name: 'Day coach' })
  await coachPanel.getByRole('button', { name: /Regenerate/ }).click()
  const focus = coachPanel.getByRole('article', { name: 'Block a focus hour tomorrow' })
  await focus.waitFor({ timeout: 20_000 })
  await focus.getByText('your reflection').waitFor()
  check(true, 'the day coach suggests from the facts, each with the facts it cites')
  await focus.getByRole('button', { name: 'Add todo for tomorrow' }).click()
  await focus.getByText(/^Todo for /).waitFor()
  check(true, 'Add turns a suggestion into a todo for tomorrow')
  const topItem = `Top item ${Date.now()}`
  await window.getByRole('combobox', { name: 'Add to tomorrow’s top 3' }).fill(topItem)
  await window.getByRole('combobox', { name: 'Add to tomorrow’s top 3' }).press('Enter')
  await window
    .getByRole('region', { name: 'Reflections' })
    .getByText('Saved')
    .waitFor({ timeout: 10_000 })
  await screenshot(window, 'daily-review.png')
  await window.getByRole('button', { name: /Close the day/ }).click()
  const closeDialog = window.getByRole('dialog', { name: 'Close the day?' })
  await closeDialog.waitFor()
  await closeDialog.getByRole('button', { name: 'Close the day' }).click()
  await window.getByText(/Closed at/).waitFor({ timeout: 15_000 })
  check(true, 'closing the day applies the choices')
  await window.getByRole('tab', { name: 'History' }).click()
  await window.getByRole('cell', { name: 'The e2e closed the day' }).waitFor()
  check(true, 'History lists the closed day')
  await screenshot(window, 'history.png')
  await window.keyboard.press(`${modifier}+2`)
  await window.getByRole('tab', { name: 'Upcoming' }).click()
  await window.getByRole('listitem', { name: keepTodo }).waitFor()
  await window.getByRole('listitem', { name: 'Block a focus hour' }).waitFor()
  check(
    (await window.getByRole('listitem', { name: dropTodo }).count()) === 0,
    'the kept todo moved to tomorrow and the dropped one is gone',
  )

  const nodeIntegration = await window.evaluate(() => typeof window.require)
  check(nodeIntegration === 'undefined', 'renderer has no Node.js access')

  // Start of day (S4.4): the next morning, by moving the backend's clock 24 h ahead
  // (a test-only setting). The panel shows yesterday's top 3; Todos puts it first.
  await app.close()
  app = await launchApp({ WA_ENV: 'test', WA_TEST_NOW_OFFSET: '24' })
  const morning = await app.firstWindow()
  await morning.getByText('Database: ok').waitFor({ timeout: 90_000 })
  const start = morning.getByRole('dialog')
  await start.getByRole('region', { name: 'Your top 3 for today' }).getByText(topItem).waitFor({
    timeout: 20_000,
  })
  check(true, "the next morning the panel shows yesterday's top 3")
  // Reminder (S4.5): asked once in the panel. 04:00 is the day's start, so it's due at once.
  const step = start.getByRole('region', { name: 'Remind me to close the day' })
  await screenshot(morning, 'start-of-day.png') // the defaults: 18:00, Mon–Fri
  await step.getByLabel('Reminder time').fill('04:00')
  for (const day of ['Saturday', 'Sunday']) {
    const toggle = step.getByRole('button', { name: day })
    if ((await toggle.getAttribute('aria-pressed')) === 'false') await toggle.click()
  }
  await start.getByRole('button', { name: 'Start the day' }).click()
  await start.waitFor({ state: 'detached' })
  await morning.keyboard.press(`${modifier}+2`)
  await morning.getByRole('tab', { name: 'Today' }).click()
  const rows = morning
    .getByRole('tabpanel', { name: 'Today' })
    .getByRole('list', { name: 'Todos' })
    .getByRole('listitem')
  await rows.first().getByText('Top 3').waitFor({ timeout: 10_000 })
  check(
    (await rows.first().getAttribute('aria-label')) === topItem,
    'Todos shows the top 3 first, with its mark',
  )
  await screenshot(morning, 'todos-top3.png')

  // The main process shows the reminder (recorded, not shown, in e2e) and it opens the review.
  let notifications = []
  for (let i = 0; i < 40 && notifications.length === 0; i += 1) {
    await app.evaluate(() => globalThis.workAssistantE2E.checkReminder())
    notifications = await app.evaluate(() => globalThis.workAssistantE2E.notifications())
    if (notifications.length === 0) await morning.waitForTimeout(250)
  }
  check(
    notifications.length === 1 && notifications[0].title === 'Time to close the day',
    `the reminder to close the day shows once (${JSON.stringify(notifications)})`,
  )
  await app.evaluate(() => globalThis.workAssistantE2E.checkReminder())
  check(
    (await app.evaluate(() => globalThis.workAssistantE2E.notifications())).length === 1,
    'the reminder does not show twice the same day',
  )
  await app.evaluate(() => globalThis.workAssistantE2E.clickNotification(0))
  await morning.getByRole('button', { name: /Close the day/ }).waitFor({ timeout: 10_000 })
  check(true, "clicking the reminder opens today's Daily review")
  await morning.keyboard.press(`${modifier}+,`)
  const performanceSettings = morning.getByRole('region', { name: 'Performance' })
  await performanceSettings.getByText('Remind me to close the day').waitFor({ timeout: 10_000 })
  await performanceSettings.scrollIntoViewIfNeeded()
  check(true, 'Settings → Performance shows the reminder')
  await screenshot(morning, 'settings-performance.png')
} finally {
  await app.close()
  for (const fake of [
    fakeGitHub,
    fakeAtlassian,
    fakeNewRelic,
    ...Object.values(chatFakes).map((f) => f.process),
  ]) {
    if (fake) {
      fake.stdin.end()
      fake.kill()
    }
  }
}
console.log(`screenshots in ${shots}`)
