/** The review page (F4 REV-FR-04, S5.4). */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { aiReview, draft, fakeReviews, json, review } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule } from '.'

let backend: ReturnType<typeof fakeReviews>

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  backend = fakeReviews([review(418, 'Webhook signature v2', { score: 92 })])
  backend.state.ai.r418 = aiReview()
  vi.stubGlobal(
    'fetch',
    async (request: Request) => (await backend.fetch(request)) ?? json({ detail: 'not here' }, 404),
  )
})

afterEach(() => vi.unstubAllGlobals())

const open = () => renderShell([featureModule], '/reviews/r418')
const diffArea = () => screen.findByRole('main', { name: 'Diff' })
const calls = (suffix: string, method = 'POST') =>
  backend.state.calls.filter((c) => c.method === method && c.path.endsWith(suffix))

describe('Review workspace (S5.4)', () => {
  it('REV-FR-04: files, the diff with findings inline, the file note on top, the details panel', async () => {
    open()
    const main = await diffArea()
    await within(main).findByText(/request\.headers\.get\("X-Sig-V2"\)/)
    expect(screen.getByRole('heading', { name: 'Webhook signature v2' })).toBeInTheDocument()

    const files = screen.getByRole('navigation', { name: 'Files' })
    expect(within(files).getByLabelText('2 open findings')).toBeInTheDocument()
    expect(within(files).getByText('not shown to the AI')).toBeInTheDocument()

    const signing = within(main).getByRole('region', { name: 'webhooks/signing.py' })
    expect(
      await within(signing).findByRole('article', { name: /== on secrets can leak timing/ }),
    ).toHaveTextContent('line 46')
    expect(within(signing).getByRole('article', { name: /Long function/ })).toHaveTextContent(
      "line 90 isn't in the diff",
    )
    expect(within(main).getByText('Binary or too large: no diff to show.')).toBeInTheDocument()

    expect(await screen.findByText('Adds the v2 signature header.')).toBeInTheDocument()
    expect(screen.getByText(/2 findings · 0 accepted · 0 dismissed/)).toBeInTheDocument()
    expect(screen.getByText('Nothing is posted to GitHub yet.')).toBeInTheDocument()
  })

  it('accept as comment makes a draft; dismiss and reopen; discarding the draft reopens it', async () => {
    const user = userEvent.setup()
    open()
    const main = await diffArea()
    const timing = await within(main).findByRole('article', { name: /leak timing/ })
    await user.click(within(timing).getByRole('button', { name: 'Accept as comment' }))
    await waitFor(() => expect(calls('/findings/f1:accept')).toHaveLength(1))
    expect(
      await within(main).findByDisplayValue('Could we use hmac.compare_digest here?'),
    ).toBeInTheDocument()
    expect(within(main).getByText(/^accepted$/)).toBeInTheDocument()
    const panel = screen.getByRole('region', { name: 'Draft comments' })
    expect(within(panel).getByText('Draft comments · 1')).toBeInTheDocument()

    const note = within(main).getByRole('article', { name: /Long function/ })
    await user.click(within(note).getByRole('button', { name: 'Dismiss' }))
    await waitFor(() => expect(calls('/findings/f2:dismiss')).toHaveLength(1))
    expect(await screen.findByText(/2 findings · 1 accepted · 1 dismissed/)).toBeInTheDocument()

    await user.click(within(panel).getByRole('button', { name: 'Discard' }))
    await waitFor(() => expect(calls('/drafts/d1', 'DELETE')).toHaveLength(1))
    expect(await within(main).findByRole('article', { name: /leak timing/ })).toBeInTheDocument()
  })

  it('my own comment on a line saves as I type, then edits; it is there when I come back', async () => {
    const user = userEvent.setup()
    const { router } = open()
    const main = await diffArea()
    await user.click(
      await within(main).findByRole('button', {
        name: 'Comment on webhooks/signing.py line 45 (old)',
      }),
    )
    const box = within(main).getByRole('textbox', { name: /line 45 \(removed\)/ })
    await user.type(box, 'Why drop the v1 check?')
    await waitFor(() => expect(calls('/drafts')).toHaveLength(1), { timeout: 2000 })
    expect(calls('/drafts')[0]?.body).toEqual({
      file: 'webhooks/signing.py',
      line: 45,
      side: 'old',
      body: 'Why drop the v1 check?',
    })
    await user.type(box, ' Clients still send it.')
    await waitFor(() => expect(calls('/drafts/d1', 'PATCH')).toHaveLength(1), { timeout: 2000 })
    expect(await within(main).findByText('Saved as a draft')).toBeInTheDocument()

    await router.navigate('/reviews')
    const row = await screen.findByRole('row', { name: 'Webhook signature v2' })
    await waitFor(() => expect(row).toHaveTextContent('1 draft comment'))
    await router.navigate('/reviews/r418')
    expect(
      await screen.findByDisplayValue('Why drop the v1 check? Clients still send it.'),
    ).toBeInTheDocument()
  })

  it('keys: n selects the next finding, a accepts it, c comments on it, Esc goes back', async () => {
    const user = userEvent.setup()
    const { router } = open()
    const main = await diffArea()
    await within(main).findByRole('article', { name: /leak timing/ })
    await user.keyboard('n')
    await user.keyboard('a')
    // file notes come first in their file, so n moved from the note to the line finding
    await waitFor(() => expect(calls('/findings/f1:accept')).toHaveLength(1))

    await user.keyboard('c')
    const box = await within(main).findByRole('textbox', { name: /comment on webhooks\/signing/ })
    expect(box).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(router.state.location.pathname).toBe('/reviews/r418')
    await user.keyboard('{Escape}')
    expect(router.state.location.pathname).toBe('/reviews')
  })

  it('a draft from an earlier visit is listed, and a PR no longer waiting says so', async () => {
    backend.state.drafts_by.r418 = [draft('d9', 'webhooks/signing.py', null, 'Nice cleanup.')]
    const first = open()
    expect(await screen.findByDisplayValue('Nice cleanup.')).toBeInTheDocument()
    first.unmount()

    renderShell([featureModule], '/reviews/r999')
    expect(
      await screen.findByText('This PR is no longer waiting on your review.'),
    ).toBeInTheDocument()
  })
})
