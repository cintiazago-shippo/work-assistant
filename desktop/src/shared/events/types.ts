/** One domain event from GET /api/v1/events/stream (specs/05-api-conventions.md §SSE). */
export interface EventEnvelope {
  /** Outbox position, also the SSE id. */
  id: string
  /** `<Context>.<PastTense>`, e.g. "Todos.TodoCompleted". */
  type: string
  occurred_at: string
  /** Module that emitted it (= the first element of that module's query keys). */
  module: string
  aggregate_id: string
  data: Record<string, unknown>
}

export type LiveState = 'connecting' | 'live' | 'reconnecting'
