import { useEffect, useRef, useState } from 'react'

import { bridge } from '@/shared/bridge'
import { isMac } from '@/shared/lib/platform'

import { QuickAdd } from './QuickAdd'

/**
 * The global quick-add window (TOD-FR-04), opened with ⌘⇧T from any app or from the menu
 * bar. Enter adds the todo and closes the window; Esc closes it.
 */
export function QuickAddWindow() {
  const input = useRef<HTMLInputElement>(null)
  const [shown, setShown] = useState(0)

  useEffect(
    () =>
      bridge().onWindowShown(() => {
        setShown((n) => n + 1) // clears what was typed last time
        requestAnimationFrame(() => input.current?.focus())
      }),
    [],
  )

  return (
    <div className="flex h-full flex-col justify-center gap-1 px-4">
      <QuickAdd
        ref={input}
        autoFocus
        resetKey={shown}
        onAdded={() => bridge().closeWindow()}
        onEscape={() => bridge().closeWindow()}
      />
      <p className="px-1 text-[11px] text-zinc-400">
        Enter to add · Esc to close · !high #tag @tomorrow · {isMac() ? '⌘⇧T' : 'Ctrl+Shift+T'} from
        any app
      </p>
    </div>
  )
}
