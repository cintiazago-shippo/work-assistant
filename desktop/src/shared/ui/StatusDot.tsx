import { cn } from './cn'

export type Tone = 'ok' | 'warn' | 'error' | 'idle'

const tones: Record<Tone, string> = {
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  error: 'bg-red-500',
  idle: 'bg-zinc-400',
}

export function StatusDot({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" title={label}>
      <span className={cn('size-2 rounded-full', tones[tone])} aria-hidden />
      <span>{label}</span>
    </span>
  )
}
