import { useEffect } from 'react'
import { useNavigate } from 'react-router'

import { isMac } from '@/shared/lib/platform'

/** ⌘⇧E / Ctrl+Shift+E from anywhere opens today's Daily review (PRF-FR-10, specs/08). */
export function EndDayShortcut() {
  const navigate = useNavigate()
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const modifier = isMac() ? event.metaKey : event.ctrlKey
      if (!modifier || !event.shiftKey || event.altKey || event.key.toLowerCase() !== 'e') return
      event.preventDefault()
      void navigate('/performance/review')
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [navigate])
  return null
}
