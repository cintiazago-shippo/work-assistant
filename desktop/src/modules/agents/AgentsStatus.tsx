import { useEffect } from 'react'
import { useNavigate } from 'react-router'

import { onDomainEvent } from '@/shared/events/live'
import { StatusDot } from '@/shared/ui/StatusDot'

import { useAgentsSummary } from './api'

/** Notify me when an agent waits for my approval (specs/04 §5). Click opens the run. */
export function useApprovalNotifications(): void {
  const navigate = useNavigate()
  useEffect(
    () =>
      onDomainEvent((event) => {
        if (event.type !== 'Agents.ApprovalRequested' || typeof Notification === 'undefined') return
        const data = event.data as { run_title?: string; action?: string; detail?: string }
        const notification = new Notification(`Agent wants to ${data.action ?? 'do something'}`, {
          body: `${data.run_title ?? ''}\n${data.detail ?? ''}`.trim(),
          tag: `approval-${event.aggregate_id}`,
        })
        notification.onclick = () => {
          window.focus()
          void navigate(`/agents?run=${event.aggregate_id}`)
        }
      }),
    [navigate],
  )
}

/** Status bar: approvals waiting and runs working; click to open Agents. */
export function AgentsStatus() {
  useApprovalNotifications()
  const summary = useAgentsSummary()
  const navigate = useNavigate()
  const s = summary.data
  if (!s || (s.waiting_approvals === 0 && s.active_runs === 0 && s.queued_runs === 0)) return null

  const label =
    s.waiting_approvals > 0
      ? `${s.waiting_approvals} waiting for you`
      : `${s.active_runs} agent${s.active_runs === 1 ? '' : 's'} working`
  return (
    <button
      type="button"
      onClick={() => void navigate('/agents')}
      className="hover:text-zinc-900 dark:hover:text-zinc-100"
    >
      <StatusDot tone={s.waiting_approvals > 0 ? 'warn' : 'ok'} label={`Agents: ${label}`} />
    </button>
  )
}
