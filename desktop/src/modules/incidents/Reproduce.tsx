import { FlaskConical } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type Hypothesis,
  type Investigation,
  type InvestigatorRun,
  type Repro,
  useRepos,
  useRuns,
  useWriteFailingTest,
} from './api'
import { FIELD } from './IncidentsPage'

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export const VERDICT: Record<Repro['verdict'], { label: string; tone: string }> = {
  fails_as_expected: {
    label: 'Test fails as expected',
    tone: 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
  },
  not_reproduced: {
    label: 'Not reproduced',
    tone: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
  },
  fails_otherwise: {
    label: 'Fails for another reason',
    tone: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  },
  could_not_run: {
    label: 'Couldn’t run the test',
    tone: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300',
  },
}

/** *Write a failing test* (INC-FR-06) on the root cause or a hypothesis: off while one is
 * being written. */
export function WriteFailingTest({
  item,
  hypothesis,
  onStarted,
}: {
  item: Investigation
  hypothesis?: Hypothesis
  onStarted?: () => void
}) {
  const runs = useRuns(item.id)
  const [open, setOpen] = useState(false)
  const writing =
    runs.data?.items.some((r) => r.profile === 'reproducer' && r.status === 'running') ?? false
  return (
    <>
      <Button className="h-7" disabled={writing} onClick={() => setOpen(true)}>
        <FlaskConical className="size-3.5" aria-hidden />
        {writing ? 'Writing a test…' : 'Write a failing test'}
      </Button>
      {open && (
        <ReproDialog
          item={item}
          hypothesis={hypothesis}
          onClose={() => setOpen(false)}
          onStarted={onStarted}
        />
      )}
    </>
  )
}

function ReproDialog({
  item,
  hypothesis,
  onClose,
  onStarted,
}: {
  item: Investigation
  hypothesis?: Hypothesis
  onClose: () => void
  onStarted?: () => void
}) {
  const repos = useRepos(item.id)
  const runs = useRuns(item.id)
  const start = useWriteFailingTest(item.id)
  const clones = repos.data?.clones ?? []
  // Default (your answer Q1): the clone and commit the latest investigator run read.
  const last = runs.data?.items.find((r) => r.profile === 'investigator' && r.repo)
  const fromRun = clones.find((c) => c.name === last?.repo)
  const [picked, setPicked] = useState<string | null>(null)
  const repo = picked ?? fromRun?.path ?? repos.data?.suggested ?? clones[0]?.path ?? ''
  const commit =
    repo && repo === fromRun?.path
      ? (last?.commit ?? null)
      : repo === repos.data?.suggested
        ? (repos.data?.commit ?? null)
        : null
  const target = hypothesis ? `“${hypothesis.statement}”` : 'the root cause'
  return (
    <Dialog title="Write a failing test" onClose={onClose} className="max-w-lg">
      <form
        className="flex flex-col gap-3 text-[13px]"
        onSubmit={(e) => {
          e.preventDefault()
          if (!repo) return
          start.mutate(
            { repo_path: repo, commit, hypothesis_id: hypothesis?.id ?? null },
            {
              onSuccess: () => {
                onClose()
                onStarted?.()
              },
            },
          )
        }}
      >
        <p>The bug reproducer writes the smallest test that fails because of {target}.</p>
        {clones.length === 0 && !repos.isPending ? (
          <p className="text-zinc-500">
            Pick a clone to write a test in: none was found under the repos folder.
          </p>
        ) : (
          <label className="flex flex-col gap-1">
            <span className="font-medium">Repository</span>
            <select
              data-autofocus
              value={repo}
              onChange={(e) => setPicked(e.target.value)}
              className={FIELD}
            >
              {clones.map((c) => (
                <option key={c.path} value={c.path}>
                  {c.name}
                  {c.path === fromRun?.path ? ' (the investigator read it)' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
        <p className="text-xs text-zinc-500">
          {commit ? `From commit ${commit.slice(0, 7)}` : 'From its default branch'}, on a new local
          branch wa/inv-{item.number}-repro.
        </p>
        <p className="text-xs text-zinc-500">
          Opus, up to $5 · writes a test on a new local branch · nothing is pushed. The app runs the
          test again to check it fails for that reason.
        </p>
        {start.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {message(start.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!repo || start.isPending}>
            Write the test
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/** The reproducer's result on the Agents tab (design S6.0). */
export function ReproDetails({ run }: { run: InvestigatorRun }) {
  const r = run.repro
  return (
    <>
      <span className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-zinc-500">
        <span>
          Branch <span className="font-mono text-zinc-700 dark:text-zinc-300">{run.branch}</span>
        </span>
        {run.commit && (
          <span>
            Commit{' '}
            <span className="font-mono text-zinc-700 dark:text-zinc-300">
              {run.commit.slice(0, 7)}
            </span>
          </span>
        )}
        <span>Not pushed</span>
      </span>
      {r && (
        <>
          <span className="text-xs">
            Added{' '}
            <span className="font-mono">
              {r.test_path}::{r.test_name}
            </span>
          </span>
          <pre
            aria-label="Test output"
            className="max-h-64 overflow-auto rounded-md bg-zinc-900 p-3 font-mono text-xs whitespace-pre-wrap text-zinc-100"
          >
            {`$ ${r.test_command}\n${r.output}`}
          </pre>
          {r.why && <span className="text-xs text-zinc-500">{r.why}</span>}
        </>
      )}
    </>
  )
}

export function VerdictChip({ repro }: { repro: Repro }) {
  const v = VERDICT[repro.verdict]
  return (
    <span className={cn('rounded-full px-2 py-0.5 text-[11px] font-semibold', v.tone)}>
      {v.label}
    </span>
  )
}
