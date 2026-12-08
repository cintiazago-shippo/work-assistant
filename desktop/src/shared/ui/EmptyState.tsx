import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

/** Explains a section and offers its primary action (specs/08 §Principles). */
export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: LucideIcon
  title: string
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-24 text-center">
      <div className="rounded-full bg-zinc-100 p-3 text-zinc-500 dark:bg-zinc-900 dark:text-zinc-400">
        <Icon className="size-6" aria-hidden />
      </div>
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="text-zinc-500 dark:text-zinc-400">{children}</p>
      {action}
    </div>
  )
}
