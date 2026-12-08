/** True on macOS (uses the preload bridge when available, the user agent otherwise). */
export function isMac(): boolean {
  return (
    (window.workAssistant?.platform ??
      (navigator.userAgent.includes('Mac') ? 'darwin' : 'other')) === 'darwin'
  )
}
