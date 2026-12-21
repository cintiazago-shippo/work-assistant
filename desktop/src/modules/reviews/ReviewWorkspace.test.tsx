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
    expect(screen.getByRole('button', { name: 'Post review…' })).toBeDisabled()
    expect(screen.getByText('Write a summary or tick a comment')).toBeInTheDocument()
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
      line_text: '    return sig == expected',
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

  it('REV-FR-05: tick comments, preview exactly what goes, post; the PR leaves', async () => {
    const user = userEvent.setup()
    backend.state.drafts_by.r418 = [
      draft('d1', 'webhooks/signing.py', 46, 'Use compare_digest'),
      draft('d2', 'webhooks/signing.py', null, 'Add a test?'),
      draft('d3', 'webhooks/signing.py', 45, 'Keep me', 'old'),
    ]
    const { router } = open()
    const panel = await screen.findByRole('region', { name: 'Draft comments' })
    const tick = (body: string) => within(panel).getByRole('checkbox', { name: `Post: ${body}` })
    expect(await within(panel).findByRole('checkbox', { name: 'Post: Keep me' })).not.toBeChecked()
    await user.click(tick('Use compare_digest'))
    await user.click(tick('Add a test?'))

    const box = screen.getByRole('region', { name: 'Submit review' })
    await user.click(within(box).getByRole('radio', { name: 'Request changes' }))
    expect(within(box).getByRole('button', { name: 'Post review…' })).toBeDisabled()
    expect(within(box).getByText('Requesting changes needs a summary')).toBeInTheDocument()
    await user.type(within(box).getByRole('textbox', { name: 'Summary' }), 'Two things')
    await user.click(within(box).getByRole('button', { name: 'Post review…' }))

    const dialog = await screen.findByRole('dialog', { name: 'Post review' })
    expect(dialog).toHaveTextContent('Request changes on webhooks #418 · posted as @cintia')
    const listed = within(dialog).getByRole('list', { name: 'Comments to post' })
    expect(
      within(listed)
        .getAllByRole('listitem')
        .map((li) => li.textContent),
    ).toEqual([
      'webhooks/signing.py:46Use compare_digest',
      'webhooks/signing.py · on the fileAdd a test?',
    ])
    expect(dialog).toHaveTextContent('1 draft stays a draft.')
    expect(calls('/submission')).toHaveLength(0) // the preview posts nothing

    await user.click(within(dialog).getByRole('button', { name: 'Post review' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reviews'))
    expect(calls('/submission')[0]?.body).toEqual({
      event: 'REQUEST_CHANGES',
      body: 'Two things',
      draft_ids: ['d1', 'd2'],
      head_sha: '3f9c2abdeadbeef',
      checked_ids: [],
    })
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Review posted on webhooks #418 with 2 comments.',
    )
    expect(await screen.findByText('Nothing is waiting on your review.')).toBeInTheDocument()
  })

  it('a comment on a changed line waits for It still fits; Remove takes it out', async () => {
    const user = userEvent.setup()
    backend.state.drafts_by.r418 = [
      draft('d1', 'webhooks/signing.py', 46, 'Use compare_digest'),
      draft('d2', 'webhooks/signing.py', 45, 'Why drop v1?', 'old'),
    ]
    backend.state.flagged = ['d1', 'd2']
    open()
    const panel = await screen.findByRole('region', { name: 'Draft comments' })
    await user.click(
      await within(panel).findByRole('checkbox', { name: 'Post: Use compare_digest' }),
    )
    await user.click(within(panel).getByRole('checkbox', { name: 'Post: Why drop v1?' }))
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    const dialog = await screen.findByRole('dialog', { name: 'Post review' })
    const post = within(dialog).getByRole('button', { name: 'Post review' })
    expect(post).toBeDisabled()
    expect(dialog).toHaveTextContent('Check 2 comments on a changed line first')

    const first = within(dialog).getByRole('listitem', { name: /line 46/ })
    expect(first).toHaveTextContent('the line changed since you wrote this')
    await user.click(within(first).getByRole('button', { name: 'It still fits' }))
    const second = within(dialog).getByRole('listitem', { name: /line 45/ })
    await user.click(within(second).getByRole('button', { name: 'Remove from this review' }))
    expect(post).toBeEnabled()
    expect(dialog).toHaveTextContent('1 draft stays a draft.')

    backend.state.refuse = "GitHub didn't take the review: Can not approve your own pull request"
    await user.click(post)
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Can not approve')
    expect(calls('/submission')[0]?.body).toMatchObject({
      draft_ids: ['d1'],
      checked_ids: ['d1'],
    })
    await user.click(within(dialog).getByRole('button', { name: 'Back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
