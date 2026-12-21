import { AlertTriangle, Check, Send } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type Draft,
  type Preview,
  type ReviewEvent,
  type ReviewItem,
  type SubmissionInput,
  usePostReview,
} from './api'

export const EVENTS: { value: ReviewEvent; label: string }[] = [
  { value: 'COMMENT', label: 'Comment' },
  { value: 'APPROVE', label: 'Approve' },
  { value: 'REQUEST_CHANGES', label: 'Request changes' },
]
const EVENT_LABEL = Object.fromEntries(EVENTS.map((e) => [e.value, e.label])) as Record<
  ReviewEvent,
  string
>

export interface SubmitState {
  event: ReviewEvent
  body: string
  ticked: string[]
}

/** Why *Post review…* is off, or null when it can open (S5.5). */
export function blocked(s: SubmitState): string | null {
  if (s.event === 'REQUEST_CHANGES' && !s.body.trim()) return 'Requesting changes needs a summary'
  if (s.event === 'COMMENT' && !s.body.trim() && s.ticked.length === 0) {
    return 'Write a summary or tick a comment'
  }
  return null
}

export const toInput = (s: SubmitState, drafts: Draft[]): SubmissionInput => ({
  event: s.event,
  body: s.body,
  // only drafts that still exist, in the list's order
  draft_ids: drafts.filter((d) => s.ticked.includes(d.id)).map((d) => d.id),
})

/** The submit box under the draft comments (design S5.0). */
export function SubmitBox({
  state,
  onChange,
  onPreview,
  previewing,
  error,
}: {
  state: SubmitState
  onChange: (s: SubmitState) => void
  onPreview: () => void
  previewing: boolean
  error: string | null
}) {
  const why = blocked(state)
  return (
    <section aria-label="Submit review" className="space-y-2">
      <div role="radiogroup" aria-label="Review event" className="flex gap-1">
        {EVENTS.map((e) => (
          <button
            key={e.value}
            type="button"
            role="radio"
            aria-checked={state.event === e.value}
            onClick={() => onChange({ ...state, event: e.value })}
            className={cn(
              'rounded-md border px-2 py-1 text-xs',
              state.event === e.value
                ? 'border-indigo-500 bg-indigo-50 font-semibold text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200'
                : 'border-zinc-200 text-zinc-600 hover:bg-zinc-50 dark:border-zinc-800 dark:text-zinc-400',
            )}
          >
            {e.label}
          </button>
        ))}
      </div>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-zinc-500">Summary</span>
        <textarea
          rows={3}
          value={state.body}
          onChange={(e) => onChange({ ...state, body: e.target.value })}
          className="resize-y rounded-md border border-zinc-300 px-2 py-1.5 outline-none focus:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-900"
        />
      </label>
      <div className="flex items-center gap-2">
        <Button onClick={onPreview} disabled={why !== null || previewing}>
          <Send className="size-3.5" aria-hidden />
          {previewing ? 'Preparing…' : 'Post review…'}
        </Button>
        <span className="text-xs text-zinc-500">{why ?? '⌘Enter'}</span>
      </div>
      {error && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-400">
          {error}
        </p>
      )}
    </section>
  )
}

/**
 * Exactly what goes to GitHub (design "Post review"). Only its *Post review* button posts
 * (SEC-NFR-16); a comment on a changed line has to be checked or removed first.
 */
export function PostPreview({
  item,
  preview,
  onRemove,
  onShow,
  onClose,
}: {
  item: ReviewItem
  preview: Preview
  /** Take a comment out of this review (it stays a draft). */
  onRemove: (draftId: string) => void
  /** Close the preview and show the comment in the diff as it is now. */
  onShow: (draftId: string) => void
  onClose: () => void
}) {
  const navigate = useNavigate()
  const post = usePostReview(item.id)
  const [checked, setChecked] = useState<string[]>([])
  const flagged = preview.comments.filter((c) => c.flagged)
  const waiting = flagged.filter((c) => !checked.includes(c.draft_id)).length
  const submit = () =>
    post.mutate(
      {
        event: preview.event as ReviewEvent,
        body: preview.body,
        draft_ids: preview.comments.map((c) => c.draft_id),
        head_sha: preview.head_sha,
        checked_ids: checked,
      },
      {
        onSuccess: (posted) =>
          void navigate('/reviews', {
            state: { posted: { ...posted, pr: `${item.repo} #${item.number}` } },
          }),
      },
    )

  return (
    <Dialog title="Post review" onClose={onClose} className="max-w-2xl">
      <div className="max-h-[65vh] space-y-3 overflow-auto text-[13px]">
        <p>
          <span className="font-semibold">{EVENT_LABEL[preview.event as ReviewEvent]}</span> on{' '}
          <span className="font-mono">
            {item.repo} #{item.number}
          </span>{' '}
          · posted as @{preview.login} · commit {preview.head_sha.slice(0, 7)}
        </p>
        {preview.body ? (
          <p className="rounded-md bg-zinc-50 p-2 whitespace-pre-wrap dark:bg-zinc-900">
            {preview.body}
          </p>
        ) : (
          <p className="text-zinc-500">No summary.</p>
        )}
        <ul aria-label="Comments to post" className="space-y-2">
          {preview.comments.map((c) => {
            const ok = checked.includes(c.draft_id)
            return (
              <li
                key={c.draft_id}
                aria-label={`Comment on ${c.file}${c.line ? ` line ${c.line}` : ''}`}
                className={cn(
                  'rounded-lg border p-2',
                  c.flagged && !ok
                    ? 'border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/30'
                    : 'border-zinc-200 dark:border-zinc-800',
                )}
              >
                <span className="block font-mono text-[11px] text-zinc-500">
                  {c.file}
                  {c.line ? `:${c.line}${c.side === 'old' ? ' (removed)' : ''}` : ' · on the file'}
                </span>
                <span className="block whitespace-pre-wrap">{c.body}</span>
                {c.flagged && (
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
                    {ok ? (
                      <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400">
                        <Check className="size-3.5" aria-hidden />
                        Checked: it still fits
                      </span>
                    ) : (
                      <>
                        <span className="inline-flex items-center gap-1 text-amber-800 dark:text-amber-300">
                          <AlertTriangle className="size-3.5" aria-hidden />
                          {c.reason}
                        </span>
                        <button
                          type="button"
                          onClick={() => onShow(c.draft_id)}
                          className="hover:underline"
                        >
                          Show the line
                        </button>
                        <button
                          type="button"
                          onClick={() => setChecked([...checked, c.draft_id])}
                          className="font-semibold hover:underline"
                        >
                          It still fits
                        </button>
                        <button
                          type="button"
                          onClick={() => onRemove(c.draft_id)}
                          className="hover:underline"
                        >
                          Remove from this review
                        </button>
                      </>
                    )}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
        {preview.comments.length === 0 && <p className="text-zinc-500">No inline comments.</p>}
        {preview.kept > 0 && (
          <p className="text-xs text-zinc-500">
            {preview.kept} {preview.kept === 1 ? 'draft stays a draft' : 'drafts stay drafts'}.
          </p>
        )}
        {post.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {post.error instanceof Error ? post.error.message : String(post.error)}
          </p>
        )}
      </div>
      <div className="mt-4 flex items-center justify-end gap-2">
        {waiting > 0 && (
          <span className="mr-auto text-xs text-amber-800 dark:text-amber-300">
            Check {waiting} {waiting === 1 ? 'comment' : 'comments'} on a changed line first
          </span>
        )}
        <Button variant="ghost" onClick={onClose}>
          Back
        </Button>
        <Button onClick={submit} disabled={waiting > 0 || post.isPending}>
          {post.isPending ? 'Posting…' : 'Post review'}
        </Button>
      </div>
    </Dialog>
  )
}
