import { useEffect } from 'react'
import { useNavigate } from 'react-router'

import { isMac } from '@/shared/lib/platform'
import type { FeatureModule } from '@/shared/modules/types'

/** ⌘/Ctrl + digit (or ",") jumps to the module with that shortcut (specs/08 §Keyboard-first). */
export function useNavShortcuts(modules: FeatureModule[]): void {
  const navigate = useNavigate()
  useEffect(() => {
    const byKey = new Map(
      modules.filter((m) => m.nav.shortcut).map((m) => [m.nav.shortcut as string, m.path]),
    )
    const onKeyDown = (event: KeyboardEvent): void => {
      const modifier = isMac() ? event.metaKey : event.ctrlKey
      if (!modifier || event.altKey || event.shiftKey) return
      const path = byKey.get(event.key)
      if (path === undefined) return
      event.preventDefault()
      void navigate(`/${path}`)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [modules, navigate])
}
