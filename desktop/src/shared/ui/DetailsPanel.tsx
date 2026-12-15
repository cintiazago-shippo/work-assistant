import { createContext, type ReactNode, useContext, useEffect } from 'react'
import { createPortal } from 'react-dom'

/**
 * The shell's right panel (specs/08): a page puts its details there (e.g. a task step's
 * live agent log, S3.5) with `<DetailsPanel>`. When a page starts showing something the
 * panel opens; the header button still closes it.
 */
export interface PanelSlot {
  /** The panel's element while it is open. */
  target: HTMLElement | null
  /** A page has content for the panel: open it. Returns the release. */
  claim: () => () => void
}

export const PanelSlotContext = createContext<PanelSlot | null>(null)

/** Renders its children in the shell's right panel (nothing outside the shell). */
export function DetailsPanel({ children }: { children: ReactNode }) {
  const slot = useContext(PanelSlotContext)
  const claim = slot?.claim
  useEffect(() => claim?.(), [claim])
  if (!slot?.target) return null
  return createPortal(children, slot.target)
}
