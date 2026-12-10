import { useState } from 'react'

import { Button } from '@/shared/ui/Button'

import { type McpServer, useCancelSignIn, useSignIn, useSignOut } from './integrationsApi'

/** Sign-in state of a server that uses OAuth (M2-D11): Sign in → the browser → back here
 * "Connected" (live, through `Integrations.*` events); Cancel; Sign out. */
export function SignIn({ server }: { server: McpServer }) {
  const signIn = useSignIn()
  const cancel = useCancelSignIn()
  const signOut = useSignOut()
  /** The check that was current when I clicked Sign in: a newer one ends the wait. */
  const [waitingSince, setWaitingSince] = useState<string | null | undefined>(undefined)
  const [link, setLink] = useState<string | null>(null)
  const waiting = waitingSince !== undefined && waitingSince === server.checked_at
  const failure = signIn.error ?? cancel.error ?? signOut.error

  const start = () => {
    const since = server.checked_at
    signIn.mutate(server.id, {
      onSuccess: ({ authorization_url: url }) => {
        if (!url) return // connected without signing in
        setWaitingSince(since)
        setLink(url)
        const bridge = window.workAssistant
        if (bridge) bridge.openExternal(url).catch(() => setLink(url))
      },
    })
  }

  if (server.status === 'connected') {
    return (
      <p className="flex flex-wrap items-center gap-2 text-xs text-zinc-500">
        <span>
          Signed in
          {server.oauth_scopes && (
            <>
              {' · '}
              <span className="font-mono" title="Permissions granted">
                {server.oauth_scopes}
              </span>
            </>
          )}
        </span>
        <Button
          variant="ghost"
          className="h-6 px-1.5 text-xs"
          disabled={signOut.isPending}
          onClick={() => signOut.mutate(server.id)}
        >
          Sign out
        </Button>
        {failure && <span role="alert">{failure.message}</span>}
      </p>
    )
  }
  if (server.status !== 'needs_sign_in') return null

  return (
    <div className="space-y-1 text-xs">
      {waiting ? (
        <p className="flex flex-wrap items-center gap-2 text-zinc-600 dark:text-zinc-300">
          <span role="status">Waiting for the browser… finish signing in there.</span>
          <Button
            key="cancel"
            variant="ghost"
            className="h-6 px-1.5 text-xs"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate(server.id)}
          >
            Cancel
          </Button>
          {link && (
            <a href={link} target="_blank" rel="noreferrer" className="text-indigo-600 underline">
              Open the sign-in page
            </a>
          )}
        </p>
      ) : (
        <p className="flex flex-wrap items-center gap-2 text-amber-700 dark:text-amber-400">
          <span>
            {server.error && server.error !== 'the server asks to sign in'
              ? `Sign-in didn’t finish: ${server.error}.`
              : 'This server asks you to sign in. Runs work without it until then.'}
          </span>
          <Button
            key="sign-in"
            variant="primary"
            className="h-6 px-2 text-xs"
            disabled={signIn.isPending}
            onClick={start}
          >
            {signIn.isPending ? 'Opening…' : 'Sign in'}
          </Button>
        </p>
      )}
      <p className="text-zinc-500">
        Opens your browser. The app asks only for read access; the token is kept in your Keychain.
      </p>
      {failure && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          {failure.message}
        </p>
      )}
    </div>
  )
}
