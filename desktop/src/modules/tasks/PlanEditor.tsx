import { ArrowDown, ArrowUp, GripVertical, Plus, Trash2 } from 'lucide-react'
import { type DragEvent, type KeyboardEvent, useState } from 'react'

import { ApiError } from '@/shared/api/client'
import { isMac } from '@/shared/lib/platform'
import { Button } from '@/shared/ui/Button'

import { type Plan, type PlanEdit, type Task, useEditPlan } from './api'

export const MAX_STEPS = 10

const FIELD =
  'w-full rounded-md border border-zinc-300 bg-transparent px-2.5 py-1.5 outline-none focus:border-indigo-500 dark:border-zinc-700'
const LABEL = 'text-xs font-medium text-zinc-600 dark:text-zinc-400'

interface StepForm {
  key: number
  title: string
  description_md: string
  criteria: string
  repo_path: string
  files: string
}

interface PlanForm {
  summary: string
  spec_md: string
  criteria: string
  risks: string
  steps: StepForm[]
}

const lines = (items: string[]) => items.join('\n')
const items = (text: string) =>
  text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)

let nextKey = 1

function formOf(plan: Plan): PlanForm {
  return {
    summary: plan.summary,
    spec_md: plan.spec_md,
    criteria: lines(plan.acceptance_criteria),
    risks: lines(plan.risks),
    steps: plan.steps.map((s) => ({
      key: nextKey++,
      title: s.title,
      description_md: s.description_md,
      criteria: lines(s.acceptance_criteria),
      repo_path: s.repo_path,
      files: lines(s.files),
    })),
  }
}

export function toRequest(form: PlanForm): PlanEdit {
  return {
    summary: form.summary,
    spec_md: form.spec_md,
    acceptance_criteria: items(form.criteria),
    risks: items(form.risks),
    steps: form.steps.map((s) => ({
      title: s.title.trim(),
      description_md: s.description_md,
      acceptance_criteria: items(s.criteria),
      repo_path: s.repo_path,
      files: items(s.files),
    })),
  }
}

/**
 * Edit the plan (S3.4): every field; add, remove and reorder steps with the ↑/↓ buttons
 * or by dragging. Saving makes a new version that needs approving again.
 */
export function PlanEditor({ task, plan, onDone }: { task: Task; plan: Plan; onDone: () => void }) {
  const save = useEditPlan()
  const [form, setForm] = useState(() => formOf(plan))
  const [dragged, setDragged] = useState<number | null>(null)

  const setStep = (key: number, change: Partial<StepForm>) =>
    setForm((f) => ({ ...f, steps: f.steps.map((s) => (s.key === key ? { ...s, ...change } : s)) }))
  const move = (index: number, to: number) =>
    setForm((f) => {
      if (to < 0 || to >= f.steps.length) return f
      const steps = [...f.steps]
      const [step] = steps.splice(index, 1)
      if (step) steps.splice(to, 0, step)
      return { ...f, steps }
    })
  const remove = (key: number) =>
    setForm((f) => ({ ...f, steps: f.steps.filter((s) => s.key !== key) }))
  const add = () =>
    setForm((f) => ({
      ...f,
      steps: [
        ...f.steps,
        {
          key: nextKey++,
          title: '',
          description_md: '',
          criteria: '',
          repo_path: task.repos[0]?.path ?? '',
          files: '',
        },
      ],
    }))

  const valid = form.steps.length >= 1 && form.steps.every((s) => s.title.trim() && s.repo_path)
  const submit = () => {
    if (valid) save.mutate({ task, plan: toRequest(form) }, { onSuccess: onDone })
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && (isMac() ? event.metaKey : event.ctrlKey)) {
      event.preventDefault()
      submit()
    } else if (event.key === 'Escape') {
      onDone()
    }
  }
  const onDrop = (event: DragEvent, index: number) => {
    event.preventDefault()
    if (dragged !== null) move(dragged, index)
    setDragged(null)
  }

  const conflict = save.error instanceof ApiError && save.error.problem.status === 412

  return (
    <form
      aria-label="Edit plan"
      onKeyDown={onKeyDown}
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
      className="space-y-4"
    >
      {plan.approved_at && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300">
          This plan is approved. Saving a change makes a new version that you approve again.
        </p>
      )}
      <label className="block space-y-1">
        <span className={LABEL}>Summary</span>
        <textarea
          rows={2}
          value={form.summary}
          onChange={(e) => setForm({ ...form, summary: e.target.value })}
          className={FIELD}
        />
      </label>

      <ol aria-label="Steps" className="space-y-3">
        {form.steps.map((step, index) => (
          <li
            key={step.key}
            aria-label={`Step ${index + 1}`}
            onDragOver={(e) => dragged !== null && e.preventDefault()}
            onDrop={(e) => onDrop(e, index)}
            className="space-y-2 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800"
          >
            <div className="flex items-center gap-2">
              <span
                draggable
                onDragStart={() => setDragged(index)}
                onDragEnd={() => setDragged(null)}
                className="cursor-grab text-zinc-400"
                title="Drag to reorder"
              >
                <GripVertical className="size-4" aria-hidden />
              </span>
              <span className="text-xs font-semibold text-zinc-500">Step {index + 1}</span>
              <span className="flex-1" />
              <Button
                variant="ghost"
                className="px-1.5"
                aria-label={`Move step ${index + 1} up`}
                disabled={index === 0}
                onClick={() => move(index, index - 1)}
              >
                <ArrowUp className="size-3.5" aria-hidden />
              </Button>
              <Button
                variant="ghost"
                className="px-1.5"
                aria-label={`Move step ${index + 1} down`}
                disabled={index === form.steps.length - 1}
                onClick={() => move(index, index + 1)}
              >
                <ArrowDown className="size-3.5" aria-hidden />
              </Button>
              <Button
                variant="ghost"
                className="px-1.5 hover:text-red-600"
                aria-label={`Remove step ${index + 1}`}
                disabled={form.steps.length === 1}
                onClick={() => remove(step.key)}
              >
                <Trash2 className="size-3.5" aria-hidden />
              </Button>
            </div>
            <div className="flex gap-2">
              <input
                aria-label={`Step ${index + 1} title`}
                value={step.title}
                placeholder="What this step does"
                onChange={(e) => setStep(step.key, { title: e.target.value })}
                className={`${FIELD} h-8 py-0 font-medium`}
              />
              <select
                aria-label={`Step ${index + 1} repo`}
                value={step.repo_path}
                onChange={(e) => setStep(step.key, { repo_path: e.target.value })}
                className={`${FIELD} h-8 w-44 py-0`}
              >
                {task.repos.map((r) => (
                  <option key={r.path} value={r.path}>
                    {r.name}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              aria-label={`Step ${index + 1} description`}
              rows={3}
              placeholder="What to change and why (markdown)"
              value={step.description_md}
              onChange={(e) => setStep(step.key, { description_md: e.target.value })}
              className={FIELD}
            />
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className={LABEL}>Done when (one per line)</span>
                <textarea
                  aria-label={`Step ${index + 1} done when`}
                  rows={2}
                  value={step.criteria}
                  onChange={(e) => setStep(step.key, { criteria: e.target.value })}
                  className={FIELD}
                />
              </label>
              <label className="space-y-1">
                <span className={LABEL}>Files likely touched (one per line)</span>
                <textarea
                  aria-label={`Step ${index + 1} files`}
                  rows={2}
                  value={step.files}
                  onChange={(e) => setStep(step.key, { files: e.target.value })}
                  className={`${FIELD} font-mono text-xs`}
                />
              </label>
            </div>
          </li>
        ))}
      </ol>
      <Button onClick={add} disabled={form.steps.length >= MAX_STEPS}>
        <Plus className="size-3.5" aria-hidden />
        Add step
      </Button>

      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-1">
          <span className={LABEL}>Acceptance criteria (one per line)</span>
          <textarea
            rows={3}
            value={form.criteria}
            onChange={(e) => setForm({ ...form, criteria: e.target.value })}
            className={FIELD}
          />
        </label>
        <label className="space-y-1">
          <span className={LABEL}>Risks (one per line)</span>
          <textarea
            rows={3}
            value={form.risks}
            onChange={(e) => setForm({ ...form, risks: e.target.value })}
            className={FIELD}
          />
        </label>
      </div>
      <label className="block space-y-1">
        <span className={LABEL}>Approach (markdown)</span>
        <textarea
          rows={5}
          value={form.spec_md}
          onChange={(e) => setForm({ ...form, spec_md: e.target.value })}
          className={FIELD}
        />
      </label>

      {save.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {conflict ? 'The task changed elsewhere — cancel and edit again.' : save.error.message}
        </p>
      )}
      <div className="flex items-center gap-2">
        <Button type="submit" variant="primary" disabled={!valid || save.isPending}>
          Save plan
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
        <span className="text-xs text-zinc-400">
          {isMac() ? '⌘' : 'Ctrl+'}Enter saves · Esc cancels
        </span>
      </div>
    </form>
  )
}
