import { create } from 'zustand'

/** One undoable action at a time, shown as a toast for 5 s (TOD-FR-03, goals S2.9). */
export interface UndoEntry {
  id: number
  message: string
  undo: () => void
}

export const UNDO_MS = 5000

interface UndoState {
  entry: UndoEntry | null
  offer: (message: string, undo: () => void) => void
  dismiss: (id?: number) => void
}

let nextId = 1

export const useUndo = create<UndoState>((set, get) => ({
  entry: null,
  offer: (message, undo) => {
    const id = nextId++
    set({ entry: { id, message, undo } })
    setTimeout(() => get().dismiss(id), UNDO_MS)
  },
  dismiss: (id) => {
    if (id === undefined || get().entry?.id === id) set({ entry: null })
  },
}))
