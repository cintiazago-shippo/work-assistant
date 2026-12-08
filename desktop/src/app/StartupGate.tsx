import { type ReactNode, useEffect, useState } from 'react'

import { useConnection } from '@/shared/api/connection'
import { bridge, type StartupStatus } from '@/shared/bridge'

import { StartupScreen } from './StartupScreen'

/** Shows startup progress until the backend is ready, then renders the app. */
export function StartupGate({
  children,
  compact = false,
}: {
  children: ReactNode
  /** Small windows (quick add) show one line instead of the full startup screen. */
  compact?: boolean
}) {
  const [status, setStatus] = useState<StartupStatus>({
    state: 'starting',
    step: 'checking-docker',
  })
  const setBackend = useConnection((s) => s.setBackend)

  useEffect(() => {
    const api = bridge()
    const unsubscribe = api.onStartupStatus(setStatus)
    void api.getStartupStatus().then(setStatus)
    return unsubscribe
  }, [])

  useEffect(() => {
    if (status.state === 'ready') setBackend(status.backend)
  }, [status, setBackend])

  if (status.state === 'ready') return children
  if (compact) {
    return (
      <p className="flex h-full items-center justify-center text-[13px] text-zinc-500">
        {status.state === 'starting'
          ? 'Work Assistant is starting…'
          : 'Work Assistant is not ready: open the app to see why.'}
      </p>
    )
  }
  return (
    <StartupScreen
      status={status}
      onRetry={() => void bridge().retryStartup()}
      onOpenLink={(url) => void bridge().openExternal(url)}
    />
  )
}
