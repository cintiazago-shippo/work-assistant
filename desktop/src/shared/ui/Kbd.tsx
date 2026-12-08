import { isMac } from '@/shared/lib/platform'

/** Keyboard shortcut hint: ⌘1 on macOS, Ctrl+1 elsewhere. */
export function Kbd({ keys }: { keys: string }) {
  return (
    <kbd className="rounded border border-zinc-300 px-1 font-sans text-[11px] text-zinc-500 dark:border-zinc-700 dark:text-zinc-400">
      {isMac() ? `⌘${keys}` : `Ctrl+${keys}`}
    </kbd>
  )
}
