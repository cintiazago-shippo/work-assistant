import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type Hypothesis,
  type Investigation,
  type InvestigationEdit,
  useAddHypothesis,
  useEditHypothesis,
  useHypotheses,
  useMarkRootCause,
} from './api'
import { FixTaskButton } from './FixTask'
import { WriteFailingTest } from './Reproduce'
import { FIELD } from './IncidentsPage'
import { TimelineList } from './TimelineTab'

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** Hypotheses (INC-FR-04, design S6.0): the root cause on top, the ranked hypotheses, and the
 * timeline beside them. */
export function HypothesesTab({
  item,
  save,
  onReproducing,
}: {
  item: Investigation
  save: (body: InvestigationEdit) => void
  /** A *Write a failing test* started: show it on Agents. */
  onReproducing?: () => void
}) {
  const query = useHypotheses(item.id)
  const [adding, setAdding] = useState(false)
  const data = query.data
  return (
    <div className="grid max-w-6xl gap-5 text-[13px] lg:grid-cols-[1fr_320px]">
      <section aria-label="Hypotheses" className="flex min-w-0 flex-col gap-3">
        {item.root_cause_md !== null && (
          <RootCause
            key={item.root_cause_md}
            item={item}
            save={save}
            onReproducing={onReproducing}
          />
        )}
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold tracking-wide text-zinc-500 uppercase">
            Hypotheses
          </h3>
          <Button onClick={() => setAdding(true)}>Add my own</Button>
        </div>
        {query.isPending && <p className="text-zinc-500">Loading…</p>}
        {query.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            The hypotheses couldn't be loaded: {message(query.error)}
          </p>
        )}
        {data && data.items.length === 0 && (
          <p className="rounded-lg border border-dashed border-zinc-300 px-4 py-8 text-center text-zinc-500 dark:border-zinc-700">
            No hypotheses yet. Investigate from the Signals tab, or add your own.
          </p>
        )}
        <ul className="flex flex-col gap-3">
          {data?.items.map((h) => (
            <HypothesisCard key={h.id} hypothesis={h} item={item} onReproducing={onReproducing} />
          ))}
        </ul>
      </section>
      <aside
        aria-label="Timeline beside the hypotheses"
        className="flex h-fit flex-col gap-3 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
      >
        <h3 className="text-xs font-semibold tracking-wide text-zinc-500 uppercase">Timeline</h3>
        <TimelineList item={item} compact />
      </aside>
      {adding && <HypothesisDialog investigationId={item.id} onClose={() => setAdding(false)} />}
    </div>
  )
}

function RootCause({
  item,
  save,
  onReproducing,
}: {
  item: Investigation
  save: (body: InvestigationEdit) => void
  onReproducing?: () => void
}) {
  const [text, setText] = useState(item.root_cause_md ?? '')
  return (
    <section
      aria-label="Root cause"
      className="flex flex-col gap-2 rounded-lg border border-indigo-200 bg-indigo-50/60 p-4 dark:border-indigo-900 dark:bg-indigo-950/30"
    >
      <div className="flex items-center gap-2">
        <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[11px] font-semibold text-white">
          Root cause
        </span>
        <span className="text-xs text-indigo-700 dark:text-indigo-300">
          {item.root_cause_hypothesis_id
            ? 'From the hypothesis you marked · edit as you like'
            : 'Edit as you like'}
        </span>
      </div>
      <label className="flex">
        <span className="sr-only">Root cause</span>
        <textarea
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onBlur={() => {
            if (text.trim() && text.trim() !== item.root_cause_md) save({ root_cause_md: text })
          }}
          className="flex-1 resize-y rounded-md border border-indigo-200 bg-white px-2.5 py-2 outline-none focus:border-indigo-500 dark:border-indigo-900 dark:bg-zinc-950"
        />
      </label>
      <div className="flex flex-wrap items-center justify-end gap-3">
        {!item.root_cause_unknown && <WriteFailingTest item={item} onStarted={onReproducing} />}
        <FixTaskButton item={item} />
      </div>
    </section>
  )
}

function origin(h: Hypothesis): string {
  if (h.added_by === 'me') return 'Yours'
  const run = h.updated_by_run ? `Run ${h.updated_by_run} · updated` : `Run ${h.run}`
  return h.edited ? `${run} · edited` : run
}

function HypothesisCard({
  hypothesis: h,
  item,
  onReproducing,
}: {
  hypothesis: Hypothesis
  item: Investigation
  onReproducing?: () => void
}) {
  const investigationId = item.id
  const edit = useEditHypothesis(investigationId)
  const mark = useMarkRootCause(investigationId)
  const [editing, setEditing] = useState(false)
  const status = (s: Hypothesis['status']) => edit.mutate({ hypothesis: h, status: s })
  const percent = Math.round(h.confidence * 100)
  return (
    <li
      aria-label={h.statement}
      className={cn(
        'flex flex-col gap-2 rounded-lg border p-4',
        h.root_cause
          ? 'border-indigo-400 dark:border-indigo-600'
          : 'border-zinc-200 dark:border-zinc-800',
        h.status === 'rejected' && 'opacity-60',
      )}
    >
      <div className="flex items-start gap-2">
        <h4
          className={cn('min-w-0 flex-1 font-semibold', h.status === 'rejected' && 'line-through')}
        >
          {h.statement}
        </h4>
        <span className="text-xs whitespace-nowrap text-zinc-500">{origin(h)}</span>
        {h.root_cause ? (
          <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[11px] font-semibold text-white">
            Root cause
          </span>
        ) : (
          <span
            className={cn(
              'rounded-full px-2 py-0.5 text-[11px] font-semibold',
              h.status === 'confirmed'
                ? 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300'
                : h.status === 'rejected'
                  ? 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300'
                  : 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
            )}
          >
            {h.status === 'confirmed' ? 'Confirmed' : h.status === 'rejected' ? 'Rejected' : 'Open'}
          </span>
        )}
      </div>
      <div className="flex items-center gap-2 text-xs text-zinc-500">
        <span>Confidence</span>
        <span
          role="meter"
          aria-label="Confidence"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-1.5 w-40 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800"
        >
          <span className="block h-full bg-indigo-500" style={{ width: `${percent}%` }} />
        </span>
        <span>{percent}%</span>
      </div>
      {h.evidence.length > 0 && (
        <ul className="list-disc pl-5 text-zinc-700 dark:text-zinc-300">
          {h.evidence.map((e, n) => (
            <li key={n}>
              {e.text}
              {e.url ? (
                <>
                  {' '}
                  <a
                    href={e.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-indigo-600 hover:underline dark:text-indigo-400"
                  >
                    link
                  </a>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {h.next_check && <p className="text-xs text-zinc-500">Next check: {h.next_check}</p>}
      {(edit.isError || mark.isError) && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-400">
          {message(edit.error ?? mark.error)}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button className="h-7" onClick={() => setEditing(true)}>
          Edit
        </Button>
        {h.status === 'rejected' ? (
          <Button className="h-7" onClick={() => status('open')}>
            Undo reject
          </Button>
        ) : (
          <Button className="h-7" onClick={() => status('rejected')}>
            Reject
          </Button>
        )}
        {h.status === 'confirmed' && !h.root_cause ? (
          <Button className="h-7" onClick={() => status('open')}>
            Undo confirm
          </Button>
        ) : h.status === 'open' ? (
          <Button className="h-7" onClick={() => status('confirmed')}>
            Confirm
          </Button>
        ) : null}
        {h.root_cause ? (
          <Button className="h-7" onClick={() => mark.mutate(null)}>
            Unmark root cause
          </Button>
        ) : h.status !== 'rejected' ? (
          <>
            <WriteFailingTest item={item} hypothesis={h} onStarted={onReproducing} />
            <Button variant="primary" className="h-7" onClick={() => mark.mutate(h.id)}>
              Mark root cause
            </Button>
          </>
        ) : null}
      </div>
      {editing && (
        <HypothesisDialog
          investigationId={investigationId}
          hypothesis={h}
          onClose={() => setEditing(false)}
        />
      )}
    </li>
  )
}

/** Add my own hypothesis, or edit one: statement, confidence, evidence (one per line) and
 * the next check. */
function HypothesisDialog({
  investigationId,
  hypothesis,
  onClose,
}: {
  investigationId: string
  hypothesis?: Hypothesis
  onClose: () => void
}) {
  const add = useAddHypothesis(investigationId)
  const edit = useEditHypothesis(investigationId)
  const saving = hypothesis ? edit : add
  const [statement, setStatement] = useState(hypothesis?.statement ?? '')
  const [confidence, setConfidence] = useState(Math.round((hypothesis?.confidence ?? 0.5) * 100))
  const [evidence, setEvidence] = useState(
    (hypothesis?.evidence ?? []).map((e) => e.text).join('\n'),
  )
  const [nextCheck, setNextCheck] = useState(hypothesis?.next_check ?? '')
  const lines = () =>
    evidence
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .map((text) => {
        const kept = hypothesis?.evidence.find((e) => e.text === text)
        return kept ?? { text }
      })
  return (
    <Dialog
      title={hypothesis ? 'Edit hypothesis' : 'Add a hypothesis'}
      onClose={onClose}
      className="w-[520px]"
    >
      <form
        className="flex flex-col gap-3 text-[13px]"
        onSubmit={(e) => {
          e.preventDefault()
          if (!statement.trim()) return
          const body = {
            statement: statement.trim(),
            confidence: confidence / 100,
            evidence: lines(),
            next_check: nextCheck.trim(),
          }
          if (hypothesis) edit.mutate({ hypothesis, ...body }, { onSuccess: onClose })
          else add.mutate(body, { onSuccess: onClose })
        }}
      >
        <label className="flex flex-col gap-1">
          <span className="font-medium">Statement</span>
          <textarea
            data-autofocus
            rows={2}
            value={statement}
            maxLength={1000}
            onChange={(e) => setStatement(e.target.value)}
            className="resize-y rounded-md border border-zinc-300 bg-transparent px-2.5 py-2 outline-none focus:border-indigo-500 dark:border-zinc-700"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Confidence · {confidence}%</span>
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={confidence}
            onChange={(e) => setConfidence(Number(e.target.value))}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Evidence (one per line)</span>
          <textarea
            rows={3}
            value={evidence}
            onChange={(e) => setEvidence(e.target.value)}
            className="resize-y rounded-md border border-zinc-300 bg-transparent px-2.5 py-2 outline-none focus:border-indigo-500 dark:border-zinc-700"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Next check</span>
          <input
            value={nextCheck}
            maxLength={1000}
            onChange={(e) => setNextCheck(e.target.value)}
            className={FIELD}
          />
        </label>
        {saving.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {message(saving.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!statement.trim() || saving.isPending}>
            {hypothesis ? 'Save' : 'Add hypothesis'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
