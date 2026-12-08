import { AlertTriangle, CheckCircle2, Circle, Container, Loader2 } from 'lucide-react'

import { APP_NAME, type StartupStatus, type StartupStep } from '@/shared/bridge'
import { Button } from '@/shared/ui/Button'

const DOCKER_URL = 'https://www.docker.com/products/docker-desktop/'

const STEPS: { step: Exclude<StartupStep, 'ready'>; label: string }[] = [
  { step: 'checking-docker', label: 'Checking Docker' },
  { step: 'downloading-database', label: 'Downloading the database (first launch only)' },
  { step: 'starting-database', label: 'Starting the database' },
  { step: 'starting-backend', label: 'Starting the backend' },
]

function Progress({ step, detail }: { step: Exclude<StartupStep, 'ready'>; detail?: string }) {
  const index = STEPS.findIndex((s) => s.step === step)
  return (
    <ol className="space-y-2" aria-label="Startup progress">
      {STEPS.map((s, i) => (
        <li key={s.step} className="flex items-center gap-2">
          {i < index ? (
            <CheckCircle2 className="size-4 text-emerald-500" aria-label="done" />
          ) : i === index ? (
            <Loader2 className="size-4 animate-spin text-indigo-500" aria-label="in progress" />
          ) : (
            <Circle className="size-4 text-zinc-300 dark:text-zinc-700" aria-label="pending" />
          )}
          <span className={i === index ? 'font-medium' : 'text-zinc-500 dark:text-zinc-400'}>
            {s.label}
            {i === index && detail ? <span className="text-zinc-500"> · {detail}</span> : null}
          </span>
        </li>
      ))}
    </ol>
  )
}

export function StartupScreen({
  status,
  onRetry,
  onOpenLink,
}: {
  status: StartupStatus
  onRetry: () => void
  onOpenLink: (url: string) => void
}) {
  return (
    <div className="drag-region flex h-full items-center justify-center p-8">
      <div className="no-drag w-full max-w-md space-y-5">
        <h1 className="text-lg font-semibold">{APP_NAME}</h1>
        {status.state === 'starting' && <Progress step={status.step} detail={status.detail} />}

        {status.state === 'docker-not-installed' && (
          <Problem icon={<Container className="size-5" />} title="Docker is needed">
            <p>The app keeps its data in a local Postgres database that runs in Docker.</p>
            <div className="flex gap-2">
              <Button variant="primary" onClick={() => onOpenLink(DOCKER_URL)}>
                Get Docker Desktop
              </Button>
              <Button onClick={onRetry}>I installed it, try again</Button>
            </div>
          </Problem>
        )}

        {status.state === 'docker-not-running' && (
          <Problem icon={<Container className="size-5" />} title="Docker is not running">
            <p>Open Docker Desktop, wait until it says it is running, then try again.</p>
            <Button variant="primary" onClick={onRetry}>
              Try again
            </Button>
          </Problem>
        )}

        {status.state === 'failed' && (
          <Problem icon={<AlertTriangle className="size-5" />} title="Something went wrong">
            <pre className="max-h-48 overflow-auto rounded-md bg-zinc-100 p-3 font-mono text-xs whitespace-pre-wrap dark:bg-zinc-900">
              {status.message}
            </pre>
            <Button variant="primary" onClick={onRetry}>
              Try again
            </Button>
          </Problem>
        )}
      </div>
    </div>
  )
}

function Problem({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode
  title: string
  children: React.ReactNode
}) {
  return (
    <div role="alert" className="space-y-3">
      <div className="flex items-center gap-2 font-semibold text-amber-600 dark:text-amber-400">
        {icon}
        <h2>{title}</h2>
      </div>
      <div className="space-y-3 text-zinc-600 dark:text-zinc-300">{children}</div>
    </div>
  )
}
