import { create } from 'zustand'

import type { BackendInfo } from '@/shared/bridge'

interface ConnectionState {
  backend: BackendInfo | null
  setBackend: (backend: BackendInfo | null) => void
}

/** Where the backend is and the session token, set once startup is ready. */
export const useConnection = create<ConnectionState>((set) => ({
  backend: null,
  setBackend: (backend) => set({ backend }),
}))
