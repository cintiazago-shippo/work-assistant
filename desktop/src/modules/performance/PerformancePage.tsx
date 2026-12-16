import { ChevronLeft, ChevronRight, Plus, Target } from 'lucide-react'
import { useState } from 'react'
import { Route, Routes, useLocation, useNavigate } from 'react-router'

import { useUndo } from '@/shared/lib/undo'
import { Button } from '@/shared/ui/Button'
import { Tabs } from '@/shared/ui/Tabs'
import { UndoToast } from '@/shared/ui/UndoToast'

import {
  type Goal,
  type GoalsOverview,
  type PeriodKind,
  useArchiveGoal,
  useRestoreGoal,
  useCreateGoal,
  useEditGoal,
  useGoalProgress,
  useGoals,
} from './api'
import { type GoalActions, GoalCard } from './GoalCard'
import { GoalForm } from './GoalForm'
import { DailyReview } from './DailyReview'
import { localToday, PERIOD_TITLE, periodLabel, shiftDay } from './format'
import { History } from './History'

const PERIODS: PeriodKind[] = ['day', 'week', 'month']

type Editing = { period: PeriodKind; goal?: Goal } | null

function Column({
  period,
  overview,
  day,
  editing,
  setEditing,
  actions,
}: {
  period: PeriodKind
  overview: GoalsOverview
  day: string
  editing: Editing
  setEditing: (editing: Editing) => void
  actions: GoalActions
}) {
  const create = useCreateGoal()
  const edit = useEditGoal()
  const goals = overview.goals.filter((g) => g.period.kind === period)
  const byId = new Map(overview.goals.map((g) => [g.id, g]))
  const childrenOf = (goal: Goal) => overview.goals.filter((g) => g.parent_id === goal.id)
  const parents = overview.goals.filter((g) => g.period.kind !== 'day')
  const close = () => {
    create.reset()
    edit.reset()
    setEditing(null)
  }

  return (
    <section aria-label={`${PERIOD_TITLE[period]} goals`} className="min-w-0 space-y-2">
      <header className="flex items-baseline justify-between gap-2 px-1">
        <h2 className="font-semibold">{PERIOD_TITLE[period]}</h2>
        <span className="truncate text-xs text-zinc-500">{periodLabel(overview[period])}</span>
      </header>

      {goals.map((goal) =>
        editing?.goal?.id === goal.id ? (
          <GoalForm
            key={goal.id}
            period={period}
            day={day}
            goal={goal}
            parents={parents}
            pending={edit.isPending}
            error={edit.error}
            onEdit={(changes) => {
              if (Object.keys(changes).length === 0) return close()
              edit.mutate({ goal, changes }, { onSuccess: close })
            }}
            onCancel={close}
          />
        ) : (
          <GoalCard
            key={goal.id}
            goal={goal}
            parent={goal.parent_id ? byId.get(goal.parent_id) : undefined}
            children={childrenOf(goal)}
            actions={actions}
          />
        ),
      )}

      {editing?.period === period && !editing.goal ? (
        <GoalForm
          period={period}
          day={day}
          parents={parents}
          pending={create.isPending}
          error={create.error}
          onCreate={(goal) => create.mutate(goal, { onSuccess: close })}
          onCancel={close}
        />
      ) : (
        <Button
          variant="ghost"
          className="w-full justify-center border border-dashed border-zinc-300 dark:border-zinc-700"
          onClick={() => setEditing({ period })}
        >
          <Plus className="size-3.5" aria-hidden />
          Add {PERIOD_TITLE[period].toLowerCase()} goal
        </Button>
      )}
    </section>
  )
}

type Tab = 'goals' | 'review' | 'history'

const TABS: { id: Tab; label: string }[] = [
  { id: 'goals', label: 'Goals' },
  { id: 'review', label: 'Daily review' },
  { id: 'history', label: 'History' },
]

/** Performance (F6): tabs Goals · Daily review · History (P1, S4.2). */
export function PerformancePage() {
  const location = useLocation()
  const navigate = useNavigate()
  const tab: Tab = location.pathname.startsWith('/performance/review')
    ? 'review'
    : location.pathname.startsWith('/performance/history')
      ? 'history'
      : 'goals'
  return (
    <div className="mx-auto max-w-6xl py-4">
      <Tabs
        label="Performance"
        tabs={TABS}
        value={tab}
        onChange={(id) => void navigate(id === 'goals' ? '/performance' : `/performance/${id}`)}
      >
        <Routes>
          <Route index element={<GoalsPanel />} />
          <Route path="review/:date?" element={<DailyReview />} />
          <Route path="history" element={<History />} />
        </Routes>
      </Tabs>
    </div>
  )
}

/** Goals for the day, week and month (PRF-FR-01..03). */
function GoalsPanel() {
  const today = localToday()
  const [day, setDay] = useState(today)
  const [editing, setEditing] = useState<Editing>(null)
  const goals = useGoals(day === today ? null : day)
  const progress = useGoalProgress()
  const archive = useArchiveGoal()
  const restore = useRestoreGoal()
  const offerUndo = useUndo((s) => s.offer)

  const actions: GoalActions = {
    check: (goal, done) => progress.mutate({ goal, done }),
    setProgress: (goal, value) => progress.mutate({ goal, progress: value }),
    edit: (goal) => setEditing({ period: goal.period.kind, goal }),
    archive: (goal) => {
      const archived = archive.mutateAsync(goal)
      offerUndo(`Archived “${goal.title}”`, () => {
        // Restore only once the archive has landed, or it would win the race.
        void archived.then(() => restore.mutate(goal)).catch(() => {})
      })
    },
  }
  const error = progress.error ?? archive.error ?? restore.error

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <h2 className="text-base font-semibold">Goals</h2>
        <span className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Previous day"
            onClick={() => setDay(shiftDay(day, -1))}
          >
            <ChevronLeft className="size-4" aria-hidden />
          </Button>
          <Button className="h-7" disabled={day === today} onClick={() => setDay(today)}>
            Today
          </Button>
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Next day"
            onClick={() => setDay(shiftDay(day, 1))}
          >
            <ChevronRight className="size-4" aria-hidden />
          </Button>
        </span>
      </div>

      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      )}
      {goals.isPending && <p className="text-zinc-500">Loading…</p>}
      {goals.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not load goals: {goals.error.message}
        </p>
      )}
      {goals.isSuccess && (
        <>
          {goals.data.goals.length === 0 && !editing && (
            <p className="flex items-center gap-2 rounded-lg bg-zinc-50 px-3 py-2 text-[13px] text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
              <Target className="size-4 shrink-0" aria-hidden />
              Set what you want to achieve today, this week and this month. “Close N todos” goals
              count your checked todos by themselves.
            </p>
          )}
          <div className="grid gap-4 md:grid-cols-3">
            {PERIODS.map((period) => (
              <Column
                key={period}
                period={period}
                overview={goals.data}
                day={day}
                editing={editing}
                setEditing={setEditing}
                actions={actions}
              />
            ))}
          </div>
        </>
      )}
      <UndoToast />
    </div>
  )
}
