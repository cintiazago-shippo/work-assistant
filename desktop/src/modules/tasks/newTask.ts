import { create } from 'zustand'

/** Whether the New task dialog is open (opened by ⌘N, the board and the dashboard). */
interface NewTaskState {
  open: boolean
  show: () => void
  hide: () => void
}

export const useNewTask = create<NewTaskState>((set) => ({
  open: false,
  show: () => set({ open: true }),
  hide: () => set({ open: false }),
}))
