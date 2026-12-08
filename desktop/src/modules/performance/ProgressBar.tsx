import { cn } from '@/shared/ui/cn'

export function ProgressBar({
  progress,
  target,
  label,
}: {
  progress: number
  target: number
  label: string
}) {
  const percent = Math.min(100, Math.round((progress / Math.max(1, target)) * 100))
  const achieved = progress >= target
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={target}
      aria-valuenow={progress}
      className="h-1.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800"
    >
      <div
        className={cn(
          'h-full rounded-full transition-[width]',
          achieved ? 'bg-emerald-500' : 'bg-indigo-500',
        )}
        style={{ width: `${percent}%` }}
      />
    </div>
  )
}
