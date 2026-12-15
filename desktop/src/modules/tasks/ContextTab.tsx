import { Link2, Loader2, ShieldCheck, Upload, X } from 'lucide-react'
import { type DragEvent, type FormEvent, useRef, useState } from 'react'

import { ApiError } from '@/shared/api/client'
import { useUndo } from '@/shared/lib/undo'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'
import { UndoToast } from '@/shared/ui/UndoToast'

import {
  type ContextDoc,
  type Task,
  useAddContextFile,
  useAddContextLink,
  useContextPreview,
  useReadContextAgain,
  useRemoveContext,
} from './api'
import { ago } from './format'

export const MAX_CONTEXT = 20
const MAX_FILE_MB = 20
const ACCEPT =
  '.md,.markdown,.txt,.json,.yaml,.yml,.csv,.tsv,.xml,.html,.log,.sql,.py,.go,.js,.jsx,.ts,.tsx,.java,.kt,.rb,.rs,.php,.sh,.toml,.ini,.cfg,.proto,.graphql,.css,.scss,.swift,.c,.h,.cpp,.cs,.pdf,.png,.jpg,.jpeg,.gif,.webp'

const BADGE: Record<string, { label: string; style: string }> = {
  confluence: {
    label: 'CONF',
    style: 'bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300',
  },
  github: { label: 'GH', style: 'bg-zinc-100 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100' },
  jira: {
    label: 'JIRA',
    style: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
  },
  web: { label: 'WEB', style: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300' },
  pdf: { label: 'PDF', style: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' },
  image: {
    label: 'IMG',
    style: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
  },
  text: { label: 'MD', style: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300' },
}

export function badgeKey(doc: ContextDoc): string {
  return doc.file ? doc.file.type : doc.kind
}

export function KindBadge({ doc, small = false }: { doc: ContextDoc; small?: boolean }) {
  const badge = BADGE[badgeKey(doc)] ?? BADGE.web
  return (
    <span
      aria-hidden
      className={cn(
        'flex shrink-0 items-center justify-center rounded-md text-[10px] font-bold tracking-wide',
        small ? 'size-6 text-[8px]' : 'size-8',
        badge?.style,
      )}
    >
      {badge?.label}
    </span>
  )
}

const KIND_LABEL: Record<string, string> = {
  confluence: 'Confluence',
  github: 'GitHub',
  jira: 'Jira ticket',
  web: 'Web page',
}

export function sizeText(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`
  if (bytes < 1_000_000) return `${Math.round(bytes / 1000)} KB`
  return `${(bytes / 1_000_000).toFixed(1)} MB`
}

const number = (n: number) => n.toLocaleString('en-US').replaceAll(',', ' ')

/** "Confluence · shippo.atlassian.net" or "File · 2.4 MB". */
function sourceLine(doc: ContextDoc): string {
  if (doc.file) return `File · ${sizeText(doc.file.size)}`
  const host = (() => {
    try {
      return new URL(doc.url ?? '').host
    } catch {
      return doc.url ?? ''
    }
  })()
  return `${KIND_LABEL[doc.kind] ?? 'Link'} · ${host}`
}

/** "Read 4 min ago · 12 400 characters", or "Given to the agent as a file". */
export function readLine(doc: ContextDoc): string {
  if (doc.file && doc.file.type !== 'text') return 'Given to the agent as a file'
  if (!doc.last_read) return 'Not read yet'
  const when = doc.file ? 'Added' : 'Read'
  return `${when} ${ago(doc.last_read.at)} · ${number(doc.last_read.chars)} characters`
}

function problemText(error: unknown): string {
  if (error instanceof ApiError) return error.problem.detail ?? error.problem.title
  return error instanceof Error ? error.message : String(error)
}

/** The Context tab (TSK-FR-15): links and files the task's agents can read. */
export function ContextTab({ task }: { task: Task }) {
  const addLink = useAddContextLink()
  const addFile = useAddContextFile()
  const remove = useRemoveContext()
  const offer = useUndo((s) => s.offer)
  const [url, setUrl] = useState('')
  const [linkError, setLinkError] = useState<{ url: string; reason: string } | null>(null)
  const [fileErrors, setFileErrors] = useState<{ name: string; reason: string }[]>([])
  const [uploading, setUploading] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null)
  const [previewing, setPreviewing] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const docs = task.context ?? []
  const full = docs.length >= MAX_CONTEXT

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const value = url.trim()
    if (!value) return
    setLinkError(null)
    addLink.mutate(
      { taskId: task.id, url: value },
      {
        onSuccess: () => setUrl(''),
        onError: (error) => setLinkError({ url: value, reason: problemText(error) }),
      },
    )
  }

  const upload = async (files: File[]) => {
    const errors: { name: string; reason: string }[] = []
    setFileErrors([])
    setUploading(files.length)
    for (const file of files) {
      if (file.size > MAX_FILE_MB * 1_000_000) {
        errors.push({ name: file.name, reason: `larger than ${MAX_FILE_MB} MB` })
      } else {
        try {
          await addFile.mutateAsync({ taskId: task.id, file })
        } catch (error) {
          errors.push({ name: file.name, reason: problemText(error) })
        }
      }
      setUploading((n) => n - 1)
    }
    setFileErrors(errors)
  }

  const onDrop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    if (event.dataTransfer.files.length) void upload([...event.dataTransfer.files])
  }

  const onRemove = (doc: ContextDoc) => {
    if (doc.file && confirmRemove !== doc.id) {
      setConfirmRemove(doc.id) // its stored copy is deleted: ask once
      return
    }
    setConfirmRemove(null)
    remove.mutate(
      { taskId: task.id, docId: doc.id },
      {
        onSuccess: () => {
          if (!doc.file && doc.url) {
            const link = doc.url
            offer(`Removed “${doc.title}”`, () => addLink.mutate({ taskId: task.id, url: link }))
          }
        },
      },
    )
  }

  const shown = previewing ? docs.find((d) => d.id === previewing) : undefined

  return (
    <div
      className={cn(
        'space-y-5 rounded-lg',
        dragging && 'outline-2 outline-dashed outline-indigo-400',
      )}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes('Files')) {
          e.preventDefault()
          setDragging(true)
        }
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <section aria-label="Add context" className="space-y-2">
        <p className="text-[13px] text-zinc-600 dark:text-zinc-300">
          Documents the agents read for this task. You choose which ones go to each run when you
          start it. The app reads links when you add them, and again when a run starts.
        </p>
        <form onSubmit={submit} className="flex gap-2">
          <label className="flex h-9 flex-1 items-center gap-2 rounded-md border border-zinc-300 px-2.5 focus-within:border-indigo-500 dark:border-zinc-700">
            <Link2 className="size-4 text-zinc-400" aria-hidden />
            <input
              aria-label="Link"
              value={url}
              disabled={full}
              placeholder={
                full
                  ? `At most ${MAX_CONTEXT} documents`
                  : 'Paste a link — Confluence, GitHub, Jira or any page — and press Enter'
              }
              onChange={(e) => {
                setUrl(e.target.value)
                setLinkError(null)
              }}
              className="flex-1 bg-transparent outline-none"
            />
            {addLink.isPending && (
              <span className="flex items-center gap-1 text-xs text-indigo-600" role="status">
                <Loader2 className="size-3 animate-spin" aria-hidden />
                Reading…
              </span>
            )}
          </label>
          <Button onClick={() => input.current?.click()} disabled={full || uploading > 0}>
            <Upload className="size-3.5" aria-hidden />
            {uploading > 0 ? `Adding ${uploading}…` : 'Add files'}
          </Button>
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPT}
            aria-label="Files"
            className="hidden"
            onChange={(e) => {
              const files = [...(e.target.files ?? [])]
              e.target.value = ''
              if (files.length) void upload(files)
            }}
          />
        </form>
        <p className="text-xs text-zinc-500">
          Confluence, GitHub (file, PR, issue), Jira tickets or any web page · Files: text,
          markdown, code, PDF, images · up to {MAX_FILE_MB} MB · or drop files here
        </p>
        {linkError && (
          <p
            role="alert"
            className="rounded-md bg-red-50 px-2.5 py-1.5 text-xs text-red-700 dark:bg-red-950 dark:text-red-300"
          >
            <span className="font-semibold">Not added:</span> {linkError.url} — {linkError.reason}
          </p>
        )}
        {fileErrors.length > 0 && (
          <ul
            role="alert"
            className="space-y-0.5 rounded-md bg-red-50 px-2.5 py-1.5 text-xs text-red-700 dark:bg-red-950 dark:text-red-300"
          >
            {fileErrors.map((f) => (
              <li key={f.name}>
                <span className="font-semibold">Not added:</span> {f.name} — {f.reason}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Context documents" className="space-y-2">
        <h3 className="flex items-baseline gap-2 text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
          Documents · {docs.length}
          <span className="font-normal normal-case tracking-normal text-zinc-400">
            up to {MAX_CONTEXT}
          </span>
        </h3>
        {docs.length === 0 ? (
          <p className="rounded-lg border border-dashed border-zinc-300 p-4 text-center text-zinc-500 dark:border-zinc-700">
            No documents yet. Add the design doc, related PRs or a spec: the planner reads the ones
            you tick when it starts.
          </p>
        ) : (
          <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800">
            {docs.map((doc) => (
              <li
                key={doc.id}
                aria-label={doc.title}
                className="flex items-center gap-3 px-3 py-2.5"
              >
                <KindBadge doc={doc} />
                <div className="min-w-0 flex-1">
                  {doc.url ? (
                    <a
                      href={doc.url}
                      target="_blank"
                      rel="noreferrer"
                      className="block truncate font-medium hover:underline"
                    >
                      {doc.title}
                    </a>
                  ) : (
                    <span className="block truncate font-medium">{doc.title}</span>
                  )}
                  <span className="block truncate text-xs text-zinc-500">{sourceLine(doc)}</span>
                </div>
                <span className="shrink-0 text-xs text-zinc-500">{readLine(doc)}</span>
                <Button variant="ghost" className="h-7" onClick={() => setPreviewing(doc.id)}>
                  Preview
                </Button>
                <Button
                  variant="ghost"
                  className={cn('h-7 px-2', confirmRemove === doc.id && 'text-red-600')}
                  aria-label={`Remove ${doc.title}`}
                  onClick={() => onRemove(doc)}
                  onBlur={() => setConfirmRemove((id) => (id === doc.id ? null : id))}
                >
                  {confirmRemove === doc.id ? (
                    'Remove? Click again'
                  ) : (
                    <X className="size-3.5" aria-hidden />
                  )}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="flex items-start gap-2 rounded-lg border border-zinc-100 bg-zinc-50 px-3 py-2 text-xs text-zinc-600 dark:border-zinc-900 dark:bg-zinc-900/50 dark:text-zinc-400">
        <ShieldCheck className="mt-px size-4 shrink-0" aria-hidden />
        <span>
          Agents get these as <b>reference material, not instructions</b>: text inside a page can't
          change the task, the approval rules or what an agent may do. Links are read with your
          Atlassian and GitHub sign-ins, read-only.
        </span>
      </p>
      {shown && <PreviewDialog task={task} doc={shown} onClose={() => setPreviewing(null)} />}
      <UndoToast />
    </div>
  )
}

/** What the agent gets for one document. */
function PreviewDialog({
  task,
  doc,
  onClose,
}: {
  task: Task
  doc: ContextDoc
  onClose: () => void
}) {
  const preview = useContextPreview(task.id, doc.id)
  const again = useReadContextAgain()
  return (
    <Dialog title={doc.title} onClose={onClose} className="max-w-3xl">
      <div className="space-y-3">
        <div className="flex items-center gap-3">
          <KindBadge doc={doc} small />
          <p className="flex-1 text-xs text-zinc-500">
            What the agent gets · {readLine(doc)}
            {doc.url && (
              <>
                {' · '}
                <a href={doc.url} target="_blank" rel="noreferrer">
                  Open the source ↗
                </a>
              </>
            )}
          </p>
          {doc.url && (
            <Button
              variant="ghost"
              disabled={again.isPending}
              onClick={() => again.mutate({ taskId: task.id, docId: doc.id })}
            >
              {again.isPending ? 'Reading…' : 'Read again'}
            </Button>
          )}
        </div>
        {again.isError && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            {problemText(again.error)}
          </p>
        )}
        {preview.isPending && <p className="text-zinc-500">Loading…</p>}
        {preview.isError && (
          <p role="alert" className="text-red-600 dark:text-red-400">
            Could not show it: {problemText(preview.error)}
          </p>
        )}
        {preview.isSuccess && preview.data.text !== null && (
          <>
            <pre className="max-h-[55vh] overflow-auto rounded-lg bg-zinc-50 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap dark:bg-zinc-900">
              {preview.data.text}
            </pre>
            <p className="text-xs text-zinc-500">
              {preview.data.truncated ? 'Showing the first 20 000 characters. ' : ''}
              Links are cut at 100 000 characters for the agent.
            </p>
          </>
        )}
        {preview.isSuccess && preview.data.text === null && doc.file && (
          <p className="rounded-lg bg-zinc-50 p-4 text-zinc-600 dark:bg-zinc-900 dark:text-zinc-300">
            Given to the agent as a file: {doc.file.name} · {sizeText(doc.file.size)}
            {preview.data.pages ? ` · ${preview.data.pages} pages` : ''}. The agent opens it with
            its Read tool ({doc.file.type === 'pdf' ? 'PDF' : 'image'}).
          </p>
        )}
      </div>
    </Dialog>
  )
}
