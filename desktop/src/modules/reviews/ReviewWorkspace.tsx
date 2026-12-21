import {
  ArrowLeft,
  Check,
  ExternalLink,
  MessageSquarePlus,
  RotateCcw,
  Sparkles,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { DetailsPanel } from '@/shared/ui/DetailsPanel'

import { SEVERITY } from './AiReview'
import {
  type AiReview,
  type DiffFile,
  type DiffLine,
  type Draft,
  type Finding,
  type ReviewItem,
  useAiReview,
  useDiff,
  useDiscardDraft,
  useDrafts,
  useEditDraft,
  type Preview,
  useFindingAction,
  usePreviewReview,
  useQueue,
  useSnoozed,
  useStartAiReview,
  useWriteDraft,
} from './api'
import { requestedFrom, size } from './format'
import { blocked, PostPreview, SubmitBox, type SubmitState, toInput } from './SubmitReview'

/** Files with more changed lines start collapsed (S5.4). */
export const COLLAPSE_LINES = 1500
const SAVE_AFTER_MS = 500
const CATEGORY: Record<string, string> = {
  bug: 'bug',
  security: 'security',
  performance: 'performance',
  test_gap: 'test gap',
  style: 'style',
}

interface Anchor {
  file: string
  line: number | null
  side: 'new' | 'old'
  /** Set once the comment being written is saved: the lists then skip that draft. */
  draftId?: string
}
const anchorKey = (a: Anchor) => `${a.file}:${a.side}:${a.line ?? 'file'}`
const lineAnchor = (file: string, l: DiffLine): Anchor =>
  l.kind === 'del'
    ? { file, line: l.old ?? null, side: 'old' }
    : { file, line: l.new ?? null, side: 'new' }
const onLine = (
  file: string,
  l: DiffLine,
  a: { file: string; line: number | null; side: string },
) =>
  a.file === file &&
  a.line !== null &&
  (a.side === 'new' ? l.kind !== 'del' && l.new === a.line : l.kind !== 'add' && l.old === a.line)

/**
 * The review page (F4 REV-FR-04, S5.4): files | the diff with the AI's findings inline and my
 * comments | the details panel (description, AI summary, draft comments). Keys: n / p finding,
 * a accept, c comment, ] / [ file, Esc back to the queue.
 */
export function ReviewWorkspace() {
  const { itemId = '' } = useParams()
  const queue = useQueue()
  const snoozed = useSnoozed(true)
  const item = [
    ...(queue.data?.items ?? []),
    ...(queue.data?.drafts ?? []),
    ...(snoozed.data?.items ?? []),
  ].find((i) => i.id === itemId)

  if (queue.isPending) return <p className="p-6 text-zinc-500">Loading…</p>
  if (!item) {
    return (
      <div className="mx-auto max-w-xl space-y-3 py-10 text-center">
        <p>This PR is no longer waiting on your review.</p>
        <Link to="/reviews" className="text-indigo-600 hover:underline dark:text-indigo-400">
          Back to the queue
        </Link>
      </div>
    )
  }
  return <Workspace item={item} />
}

function Workspace({ item }: { item: ReviewItem }) {
  const navigate = useNavigate()
  const diff = useDiff(item.id)
  const drafts = useDrafts(item.id)
  const ai = useAiReview(item.id)
  const act = useFindingAction(item.id)
  const [composing, setComposing] = useState<Anchor | null>(null)
  const [focusDraft, setFocusDraft] = useState<string | null>(null)
  const [selected, setSelected] = useState(0)
  const [fileAt, setFileAt] = useState(0)
  const [submit, setSubmit] = useState<SubmitState>({ event: 'COMMENT', body: '', ticked: [] })
  const [preview, setPreview] = useState<Preview | null>(null)
  const previewing = usePreviewReview(item.id)

  const files = useMemo(() => diff.data?.files ?? [], [diff.data])
  const review = ai.data?.state === 'done' ? ai.data : null
  // Open findings in diff order: by file as listed, file notes first, then by line
  const open = useMemo(() => {
    if (!review) return []
    const order = new Map(files.map((f, n) => [f.path, n]))
    return review.findings
      .filter((f) => !f.outcome)
      .sort(
        (a, b) =>
          (order.get(a.file) ?? 999) - (order.get(b.file) ?? 999) ||
          Number(a.on_diff) - Number(b.on_diff) ||
          a.line - b.line,
      )
  }, [review, files])
  const current = open[Math.min(selected, Math.max(open.length - 1, 0))]

  const draftList = drafts.data?.items ?? []
  const openPreview = () => {
    if (blocked(submit) || previewing.isPending) return
    previewing.mutate(toInput(submit, draftList), { onSuccess: setPreview })
  }
  const showDraft = (id: string) =>
    document
      .getElementById(`draft-${id}`)
      ?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })

  const accept = (f: Finding, thenEdit = false) =>
    act.mutate(
      { findingId: f.id, action: 'accept' },
      { onSuccess: (draft) => thenEdit && draft && setFocusDraft(draft.id) },
    )

  // Keys (only when not typing in a field)
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  useEffect(() => {
    keys.current = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target?.closest('[role="dialog"]')) return
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault()
        openPreview() // never posts: the preview's button does
        return
      }
      if (target?.closest('input, textarea, [contenteditable="true"], [role="menu"]')) return
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const scrollTo = (id: string) =>
        document.getElementById(id)?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
      if (e.key === 'Escape') {
        e.preventDefault()
        void navigate('/reviews')
      } else if ((e.key === 'n' || e.key === 'p') && open.length) {
        e.preventDefault()
        const next = (selected + (e.key === 'n' ? 1 : open.length - 1)) % open.length
        setSelected(next)
        const f = open[next]
        if (f) scrollTo(`finding-${f.id}`)
      } else if (e.key === 'a' && current) {
        e.preventDefault()
        accept(current)
      } else if (e.key === 'c' && current) {
        e.preventDefault()
        setComposing({
          file: current.file,
          line: current.on_diff ? current.line : null,
          side: current.side === 'old' ? 'old' : 'new',
        })
      } else if ((e.key === ']' || e.key === '[') && files.length) {
        e.preventDefault()
        const next = (fileAt + (e.key === ']' ? 1 : files.length - 1)) % files.length
        setFileAt(next)
        scrollTo(`file-${next}`)
      }
    }
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keys.current(e)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const allDrafts = draftList
  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-zinc-200 px-4 py-2.5 dark:border-zinc-800">
        <Link
          to="/reviews"
          aria-label="Back to the queue"
          className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <ArrowLeft className="size-4" aria-hidden />
        </Link>
        <h2 className="min-w-0 truncate font-semibold">{item.title}</h2>
        <span className="text-xs text-zinc-500">
          <span className="font-mono">{item.repo}</span> #{item.number} · {item.author} · requested
          from {requestedFrom(item) === 'You' ? 'you' : requestedFrom(item)} · {size(item)}
        </span>
        <a
          href={item.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-xs text-zinc-600 hover:underline dark:text-zinc-400"
        >
          <ExternalLink className="size-3.5" aria-hidden />
          Open on GitHub
        </a>
        <span className="flex-1" />
        <span className="text-xs text-zinc-500">
          n / p finding · a accept · c comment · ] / [ file · Esc queue
        </span>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav
          aria-label="Files"
          className="w-60 shrink-0 overflow-auto border-r border-zinc-200 p-2 text-[13px] dark:border-zinc-800"
        >
          <ul className="space-y-0.5">
            {files.map((f, n) => {
              const count = open.filter((x) => x.file === f.path).length
              return (
                <li key={f.path}>
                  <a
                    href={`#file-${n}`}
                    onClick={() => setFileAt(n)}
                    className={cn(
                      'flex items-center gap-2 rounded px-2 py-1 hover:bg-zinc-100 dark:hover:bg-zinc-800',
                      n === fileAt && 'bg-zinc-100 dark:bg-zinc-800',
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate font-mono text-xs" title={f.path}>
                      {f.path.split('/').pop()}
                    </span>
                    {count > 0 && (
                      <span
                        aria-label={`${count} open findings`}
                        className="rounded-full bg-orange-100 px-1.5 text-[11px] font-semibold text-orange-800 dark:bg-orange-950 dark:text-orange-300"
                      >
                        {count}
                      </span>
                    )}
                    <span className="font-mono text-[11px] text-zinc-500">
                      +{f.additions} −{f.deletions}
                    </span>
                  </a>
                  {!f.shown_to_ai && (
                    <span className="block px-2 text-[11px] text-zinc-500">
                      not shown to the AI
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </nav>
        <main className="min-w-0 flex-1 space-y-4 overflow-auto p-4" aria-label="Diff">
          {diff.isPending && <p className="text-zinc-500">Loading the diff…</p>}
          {diff.isError && (
            <p role="alert" className="text-red-700 dark:text-red-400">
              Couldn't load the diff: {String(diff.error)}
            </p>
          )}
          {files.map((f, n) => (
            <FileDiff
              key={f.path}
              index={n}
              file={f}
              item={item}
              review={review}
              current={current?.id ?? null}
              drafts={allDrafts.filter((d) => d.file === f.path)}
              composing={composing}
              onCompose={setComposing}
              focusDraft={focusDraft}
              onAccept={accept}
            />
          ))}
        </main>
      </div>
      <DetailsPanel>
        <SidePanel
          item={item}
          description={diff.data?.body ?? null}
          ai={ai.data ?? null}
          drafts={allDrafts}
          onShowDraft={showDraft}
          submit={submit}
          onSubmitChange={setSubmit}
          onPreview={openPreview}
          previewing={previewing.isPending}
          previewError={
            previewing.isError
              ? previewing.error instanceof Error
                ? previewing.error.message
                : String(previewing.error)
              : null
          }
        />
      </DetailsPanel>
      {preview && (
        <PostPreview
          item={item}
          preview={preview}
          onClose={() => setPreview(null)}
          onShow={(id) => {
            setPreview(null)
            window.setTimeout(() => showDraft(id), 0)
          }}
          onRemove={(id) => {
            setSubmit({ ...submit, ticked: submit.ticked.filter((t) => t !== id) })
            setPreview({
              ...preview,
              comments: preview.comments.filter((c) => c.draft_id !== id),
              kept: preview.kept + 1,
            })
          }}
        />
      )}
    </div>
  )
}

function FileDiff({
  index,
  file,
  item,
  review,
  current,
  drafts,
  composing,
  onCompose,
  focusDraft,
  onAccept,
}: {
  index: number
  file: DiffFile
  item: ReviewItem
  review: AiReview | null
  current: string | null
  drafts: Draft[]
  composing: Anchor | null
  onCompose: (a: Anchor | null) => void
  focusDraft: string | null
  onAccept: (f: Finding, thenEdit?: boolean) => void
}) {
  const big = file.additions + file.deletions > COLLAPSE_LINES
  const [shown, setShown] = useState(!big)
  const findings = (review?.findings ?? []).filter((f) => f.file === file.path)
  const notes = findings.filter((f) => !f.on_diff)
  const fileDrafts = drafts.filter((d) => d.line === null && d.id !== composing?.draftId)
  const composingHere = composing?.file === file.path ? composing : null

  return (
    <section
      id={`file-${index}`}
      aria-label={file.path}
      className="scroll-mt-4 overflow-hidden rounded-lg border border-zinc-200 dark:border-zinc-800"
    >
      <header className="flex items-center gap-2 border-b border-zinc-200 bg-zinc-50 px-3 py-1.5 dark:border-zinc-800 dark:bg-zinc-900">
        <span className="min-w-0 flex-1 truncate font-mono text-xs font-semibold">{file.path}</span>
        <span className="font-mono text-xs text-zinc-500">
          +{file.additions} −{file.deletions}
        </span>
        <button
          type="button"
          onClick={() => onCompose({ file: file.path, line: null, side: 'new' })}
          className="rounded px-1.5 text-xs text-zinc-600 hover:bg-zinc-200 dark:text-zinc-400 dark:hover:bg-zinc-800"
        >
          Comment on file
        </button>
      </header>
      {notes.map((f) => (
        <FindingCard
          key={f.id}
          item={item}
          finding={f}
          current={current === f.id}
          onAccept={onAccept}
        />
      ))}
      {fileDrafts.map((d) => (
        <DraftEditor key={d.id} item={item} draft={d} autoFocus={focusDraft === d.id} />
      ))}
      {composingHere?.line === null && (
        <DraftEditor
          item={item}
          anchor={composingHere}
          autoFocus
          onClose={() => onCompose(null)}
          onCreated={(id) => onCompose({ ...composingHere, draftId: id })}
        />
      )}
      {file.binary ? (
        <p className="px-3 py-2 text-xs text-zinc-500">Binary or too large: no diff to show.</p>
      ) : !shown ? (
        <div className="flex items-center gap-2 px-3 py-2 text-xs text-zinc-500">
          {file.additions + file.deletions} changed lines.
          <Button className="h-7 px-2 text-xs" onClick={() => setShown(true)}>
            Show diff
          </Button>
        </div>
      ) : (
        <table className="w-full border-collapse font-mono text-[12px] leading-5">
          <tbody>
            {file.hunks.map((h, hn) => (
              <HunkRows
                key={hn}
                header={h.header}
                lines={h.lines}
                file={file.path}
                item={item}
                findings={findings.filter((f) => f.on_diff)}
                drafts={drafts.filter((d) => d.line !== null && d.id !== composing?.draftId)}
                current={current}
                composing={composingHere}
                onCompose={onCompose}
                focusDraft={focusDraft}
                onAccept={onAccept}
              />
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function HunkRows({
  header,
  lines,
  file,
  item,
  findings,
  drafts,
  current,
  composing,
  onCompose,
  focusDraft,
  onAccept,
}: {
  header: string
  lines: DiffLine[]
  file: string
  item: ReviewItem
  findings: Finding[]
  drafts: Draft[]
  current: string | null
  composing: Anchor | null
  onCompose: (a: Anchor | null) => void
  focusDraft: string | null
  onAccept: (f: Finding, thenEdit?: boolean) => void
}) {
  return (
    <>
      <tr>
        <td
          colSpan={4}
          className="bg-sky-50 px-3 py-0.5 text-[11px] text-sky-800 dark:bg-sky-950/40 dark:text-sky-300"
        >
          {header}
        </td>
      </tr>
      {lines.map((l, n) => {
        const anchor = lineAnchor(file, l)
        const here = findings.filter((f) => onLine(file, l, f))
        const mine = drafts.filter((d) => onLine(file, l, d))
        const writing = composing && anchorKey(composing) === anchorKey(anchor)
        const tone =
          l.kind === 'add'
            ? 'bg-emerald-50 dark:bg-emerald-950/30'
            : l.kind === 'del'
              ? 'bg-red-50 dark:bg-red-950/30'
              : ''
        return (
          <FragmentRows key={n}>
            <tr className={tone}>
              <td className="w-10 px-1 text-right text-zinc-400 select-none">{l.old ?? ''}</td>
              <td className="w-10 px-1 text-right select-none">
                <button
                  type="button"
                  aria-label={`Comment on ${file} line ${anchor.line} (${anchor.side})`}
                  onClick={() => onCompose(anchor)}
                  className="w-full text-right text-zinc-400 hover:text-indigo-600"
                >
                  {l.new ?? ''}
                </button>
              </td>
              <td className="w-4 text-center text-zinc-500 select-none">
                {l.kind === 'add' ? '+' : l.kind === 'del' ? '−' : ''}
              </td>
              <td className="pr-3 whitespace-pre-wrap break-all">{l.text}</td>
            </tr>
            {(here.length > 0 || mine.length > 0 || writing) && (
              <tr>
                <td colSpan={4} className="bg-white font-sans dark:bg-zinc-950">
                  {here.map((f) => (
                    <FindingCard
                      key={f.id}
                      item={item}
                      finding={f}
                      current={current === f.id}
                      onAccept={onAccept}
                    />
                  ))}
                  {mine.map((d) => (
                    <DraftEditor key={d.id} item={item} draft={d} autoFocus={focusDraft === d.id} />
                  ))}
                  {writing && (
                    <DraftEditor
                      item={item}
                      anchor={anchor}
                      autoFocus
                      onClose={() => onCompose(null)}
                      onCreated={(id) => onCompose({ ...anchor, draftId: id })}
                      lineText={l.text}
                    />
                  )}
                </td>
              </tr>
            )}
          </FragmentRows>
        )
      })}
    </>
  )
}

function FragmentRows({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}

function FindingCard({
  item,
  finding,
  current,
  onAccept,
}: {
  item: ReviewItem
  finding: Finding
  current: boolean
  onAccept: (f: Finding, thenEdit?: boolean) => void
}) {
  const act = useFindingAction(item.id)
  const label = `${finding.severity} · ${CATEGORY[finding.category] ?? finding.category}`
  if (finding.outcome) {
    return (
      <div
        id={`finding-${finding.id}`}
        className="mx-3 my-1.5 flex items-center gap-2 text-xs text-zinc-500"
      >
        {finding.outcome === 'accepted' ? (
          <Check className="size-3.5 text-emerald-600" aria-hidden />
        ) : (
          <X className="size-3.5" aria-hidden />
        )}
        <span>
          <span className="capitalize">{finding.outcome}</span> · {label} — {finding.message}
        </span>
        <button
          type="button"
          onClick={() => act.mutate({ findingId: finding.id, action: 'reopen' })}
          className="inline-flex items-center gap-1 hover:underline"
        >
          <RotateCcw className="size-3" aria-hidden />
          Reopen
        </button>
      </div>
    )
  }
  return (
    <article
      id={`finding-${finding.id}`}
      aria-label={`Finding: ${finding.message}`}
      className={cn(
        'mx-3 my-2 space-y-1.5 rounded-lg border p-2.5 text-[13px]',
        current
          ? 'border-indigo-400 ring-2 ring-indigo-200 dark:ring-indigo-900'
          : 'border-orange-200 dark:border-orange-900',
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn(
            'rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize',
            SEVERITY[finding.severity],
          )}
        >
          {label}
        </span>
        <span className="text-xs text-zinc-500">
          {finding.on_diff
            ? `line ${finding.line}`
            : `file note · line ${finding.line} isn't in the diff`}
        </span>
      </div>
      <p>{finding.message}</p>
      <p className="text-xs text-zinc-600 dark:text-zinc-400">
        Suggested comment: “{finding.suggested_comment}”
      </p>
      <div className="flex gap-1.5">
        <Button
          variant="ghost"
          className="h-7 px-2 text-xs"
          onClick={() => act.mutate({ findingId: finding.id, action: 'dismiss' })}
        >
          Dismiss
        </Button>
        <Button
          variant="ghost"
          className="h-7 px-2 text-xs"
          onClick={() => onAccept(finding, true)}
        >
          Edit
        </Button>
        <Button className="h-7 px-2 text-xs" onClick={() => onAccept(finding)}>
          Accept as comment
        </Button>
      </div>
    </article>
  )
}

/** A comment I'm writing: saved as I type (half a second after I stop), on a line or a file. */
function DraftEditor({
  item,
  draft,
  anchor,
  autoFocus = false,
  onClose,
  onCreated,
  lineText,
}: {
  item: ReviewItem
  draft?: Draft
  anchor?: Anchor
  autoFocus?: boolean
  onClose?: () => void
  onCreated?: (id: string) => void
  /** The line's text as shown, kept with the draft (S5.5's moved-line check). */
  lineText?: string
}) {
  const write = useWriteDraft(item.id)
  const edit = useEditDraft(item.id)
  const discard = useDiscardDraft(item.id)
  const [text, setText] = useState(draft?.body ?? '')
  const [savedId, setSavedId] = useState<string | null>(draft?.id ?? null)
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'error'>(
    draft ? 'saved' : 'idle',
  )
  const timer = useRef<number | undefined>(undefined)
  const where = draft ?? anchor
  const label = where
    ? where.line === null
      ? `Your comment on ${where.file}`
      : `Your comment · line ${where.line}${where.side === 'old' ? ' (removed)' : ''}`
    : 'Your comment'

  useEffect(() => () => window.clearTimeout(timer.current), [])

  // A create in flight: later text waits for its id, then goes as an edit
  const creating = useRef(false)
  const latest = useRef(text)
  const save = (value: string) => {
    const body = value.trim()
    latest.current = value
    if (!body || creating.current) return
    setState('saving')
    const done = { onSuccess: () => setState('saved'), onError: () => setState('error') }
    if (savedId) {
      edit.mutate({ id: savedId, body }, done)
    } else if (anchor) {
      creating.current = true
      write.mutate(
        {
          file: anchor.file,
          line: anchor.line,
          side: anchor.side,
          body,
          line_text: anchor.line === null ? null : (lineText ?? null),
        },
        {
          onSuccess: (created) => {
            creating.current = false
            setSavedId(created.id)
            setState('saved')
            onCreated?.(created.id)
            const now = latest.current.trim()
            if (now && now !== body) {
              setState('saving')
              edit.mutate({ id: created.id, body: now }, done)
            }
          },
          onError: () => {
            creating.current = false
            setState('error')
          },
        },
      )
    }
  }
  const onChange = (value: string) => {
    setText(value)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => save(value), SAVE_AFTER_MS)
  }

  return (
    <div
      id={savedId ? `draft-${savedId}` : undefined}
      className="mx-3 my-2 flex flex-col gap-1.5 rounded-lg border border-indigo-200 bg-white p-2.5 text-[13px] dark:border-indigo-900 dark:bg-zinc-950"
    >
      <label className="flex flex-col gap-1">
        <span className="text-xs font-semibold text-indigo-800 dark:text-indigo-300">{label}</span>
        <textarea
          rows={2}
          value={text}
          autoFocus={autoFocus}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.preventDefault()
              e.stopPropagation()
              window.clearTimeout(timer.current)
              if (text.trim()) save(text)
              ;(e.target as HTMLTextAreaElement).blur()
              onClose?.()
            }
          }}
          className="resize-y rounded-md border border-zinc-300 px-2 py-1.5 font-sans outline-none focus:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-900"
        />
      </label>
      <div className="flex items-center gap-2 text-xs text-zinc-500">
        <span role="status" className="flex-1">
          {state === 'saving'
            ? 'Saving…'
            : state === 'saved'
              ? 'Saved as a draft'
              : state === 'error'
                ? "Couldn't save: try again"
                : 'Start typing; it saves as a draft'}
        </span>
        <Button
          variant="ghost"
          className="h-7 px-2 text-xs"
          onClick={() => {
            window.clearTimeout(timer.current)
            if (savedId) discard.mutate(savedId)
            onClose?.()
          }}
        >
          Discard
        </Button>
      </div>
    </div>
  )
}

function SidePanel({
  item,
  description,
  ai,
  drafts,
  onShowDraft,
  submit,
  onSubmitChange,
  onPreview,
  previewing,
  previewError,
}: {
  item: ReviewItem
  description: string | null
  ai: AiReview | null
  drafts: Draft[]
  onShowDraft: (id: string) => void
  submit: SubmitState
  onSubmitChange: (s: SubmitState) => void
  onPreview: () => void
  previewing: boolean
  previewError: string | null
}) {
  const start = useStartAiReview()
  const discard = useDiscardDraft(item.id)
  const accepted = ai?.findings.filter((f) => f.outcome === 'accepted').length ?? 0
  const dismissed = ai?.findings.filter((f) => f.outcome === 'dismissed').length ?? 0
  return (
    <div className="flex min-h-0 flex-col gap-4 overflow-auto p-4 text-[13px]">
      <details open>
        <summary className="cursor-pointer font-semibold">Description</summary>
        <p className="mt-1.5 whitespace-pre-wrap text-zinc-700 dark:text-zinc-300">
          {description === null ? 'Loading…' : description.trim() || 'No description.'}
        </p>
      </details>
      <section aria-label="AI summary" className="space-y-1.5">
        <h3 className="font-semibold">AI review</h3>
        {!ai && <p className="text-zinc-500">No AI review yet.</p>}
        {ai?.state === 'running' && <p className="text-zinc-500">Running…</p>}
        {ai?.state === 'failed' && (
          <p className="text-red-700 dark:text-red-400">Failed: {ai.error}</p>
        )}
        {ai?.state === 'done' && (
          <>
            <p>
              <span className="font-medium capitalize">Risk {ai.risk}</span> · {ai.summary}
            </p>
            {ai.risk_reason && <p className="text-zinc-600 dark:text-zinc-400">{ai.risk_reason}</p>}
            <p className="text-xs text-zinc-500">
              Commit {ai.head_sha.slice(0, 7)} · Opus
              {ai.cost_usd != null && ` · $${ai.cost_usd.toFixed(2)}`} ·{' '}
              {ai.checkout ? 'read a checkout' : 'diff only'}
              {ai.stale && ' · for an older commit'}
            </p>
            <p className="text-xs">
              {ai.findings.length} {ai.findings.length === 1 ? 'finding' : 'findings'} · {accepted}{' '}
              accepted · {dismissed} dismissed
            </p>
          </>
        )}
        {ai?.state !== 'running' && (
          <Button
            className="h-7 px-2 text-xs"
            onClick={() => start.mutate(item.id)}
            disabled={start.isPending}
          >
            <Sparkles className="size-3.5" aria-hidden />
            {ai ? 'Run again' : 'AI review'}
          </Button>
        )}
      </section>
      <section aria-label="Draft comments" className="space-y-1.5">
        <h3 className="font-semibold">Draft comments · {drafts.length}</h3>
        {drafts.length === 0 && (
          <p className="text-zinc-500">
            <MessageSquarePlus className="mr-1 inline size-3.5" aria-hidden />
            Click a line number or press c to write one.
          </p>
        )}
        <ul className="space-y-1.5">
          {drafts.map((d) => (
            <li
              key={d.id}
              className="flex gap-2 rounded-lg border border-zinc-200 p-2 dark:border-zinc-800"
            >
              <input
                type="checkbox"
                aria-label={`Post: ${d.body}`}
                checked={submit.ticked.includes(d.id)}
                onChange={(e) =>
                  onSubmitChange({
                    ...submit,
                    ticked: e.target.checked
                      ? [...submit.ticked, d.id]
                      : submit.ticked.filter((t) => t !== d.id),
                  })
                }
                className="mt-0.5 size-4 shrink-0 accent-indigo-600"
              />
              <div className="min-w-0 flex-1">
                <button
                  type="button"
                  onClick={() => onShowDraft(d.id)}
                  className="block w-full text-left"
                >
                  <span className="block font-mono text-[11px] text-zinc-500">
                    {d.file}
                    {d.line !== null && `:${d.line}`}
                  </span>
                  <span className="line-clamp-3">{d.body}</span>
                </button>
                <button
                  type="button"
                  onClick={() => discard.mutate(d.id)}
                  className="mt-1 text-xs text-zinc-500 hover:underline"
                >
                  Discard
                </button>
              </div>
            </li>
          ))}
        </ul>
        {drafts.length > 0 && (
          <p className="text-xs text-zinc-500">Tick the comments to post; the rest stay drafts.</p>
        )}
      </section>
      <SubmitBox
        state={submit}
        onChange={onSubmitChange}
        onPreview={onPreview}
        previewing={previewing}
        error={previewError}
      />
    </div>
  )
}
