import { ArrowRight } from 'lucide-react'
import { useNavigate } from 'react-router'

import { Button } from '@/shared/ui/Button'

import { useQueue } from './api'

/** *Review next PR* (DSH-FR-03, S5.2-D1: no shortcut): opens the queue's top PR on its review
 * page (S5.4). Disabled,
 * with the reason, when nothing is waiting. */
export function ReviewNextButton() {
  const queue = useQueue()
  const navigate = useNavigate()
  const next = queue.data?.items[0]
  return (
    <Button
      onClick={() => next && void navigate(`/reviews/${next.id}`)}
      disabled={!next}
      title={next ? `Open ${next.title}` : 'Nothing waiting on your review'}
    >
      <ArrowRight className="size-3.5" aria-hidden />
      Review next PR
    </Button>
  )
}
