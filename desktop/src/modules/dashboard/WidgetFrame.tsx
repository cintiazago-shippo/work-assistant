import { AlertTriangle, ArrowRight } from 'lucide-react'
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Link } from 'react-router'

import type { WidgetDefinition } from '@/shared/modules/types'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

const SPAN: Record<1 | 2 | 3, string> = {
  1: '',
  2: 'lg:col-span-2',
  3: 'md:col-span-2 lg:col-span-3',
}

class Boundary extends Component<{ title: string; children: ReactNode }, { error: Error | null }> {
  override state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  override componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`widget "${this.props.title}" failed`, error, info.componentStack)
  }

  override render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="space-y-2 text-[13px]">
        <p className="flex items-center gap-2 text-red-600 dark:text-red-400">
          <AlertTriangle className="size-4" aria-hidden />
          Could not show this: {this.state.error.message}
        </p>
        <Button className="h-7" onClick={() => this.setState({ error: null })}>
          Try again
        </Button>
      </div>
    )
  }
}

/** A dashboard tile. A failing widget shows an error tile, never a broken page (DSH-NFR-02). */
export function WidgetFrame({ widget }: { widget: WidgetDefinition }) {
  const Body = widget.component
  return (
    <section
      aria-label={widget.title}
      className={cn(
        'flex min-w-0 flex-col gap-3 rounded-xl border border-zinc-200 p-4 dark:border-zinc-800',
        SPAN[widget.span ?? 1],
      )}
    >
      <header className="flex items-center justify-between">
        <h2 className="text-[13px] font-semibold tracking-wide text-zinc-500 uppercase">
          {widget.title}
        </h2>
        {widget.link && (
          <Link
            to={widget.link}
            aria-label={`Open ${widget.title}`}
            className="flex items-center gap-1 text-xs text-zinc-500 hover:text-indigo-600 dark:hover:text-indigo-400"
          >
            View all <ArrowRight className="size-3" aria-hidden />
          </Link>
        )}
      </header>
      <Boundary title={widget.title}>
        <Body />
      </Boundary>
    </section>
  )
}
