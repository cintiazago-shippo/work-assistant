import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { ContextDoc } from '@/modules/tasks/api'
import { fakeTasks, jira, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { chosenIds } from './ContextPicker'
import { readLine } from './ContextTab'

let backend: ReturnType<typeof fakeTasks>
const CONF = 'https://shippo.atlassian.net/wiki/spaces/ENG/pages/2190/Manifests'
const PR = 'https://github.com/goshippo/manifestService/pull/412'

function doc(id: string, title: string, extra: Partial<ContextDoc> = {}): ContextDoc {
  return {
    id,
    kind: 'confluence',
    title,
    url: CONF,
    file: null,
    added_at: '2026-12-15T12:00:00Z',
    last_read: { at: '2026-12-15T12:00:00Z', chars: 12400 },
    ...extra,
  }
}

const PDF = doc('p1', 'Carrier spec v3.pdf', {
  kind: 'file',
  url: null,
  file: {
    name: 'Carrier spec v3.pdf',
    size: 2_400_000,
    media_type: 'application/pdf',
    type: 'pdf',
  },
  last_read: null,
})
const REPOS = [{ path: `${ROOT}/manifestService`, name: 'manifestService', base_branch: 'main' }]

function start(context: ContextDoc[] = [], path = '/tasks/1?tab=context') {
  backend = fakeTasks([makeTask('1', 'Manifests', { jira: jira('CET-88'), repos: REPOS, context })])
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], path)
}

const calls = (method: string, suffix: string) =>
  backend.state.calls.filter((c) => c.method === method && c.path.endsWith(suffix))

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})
afterEach(() => vi.unstubAllGlobals())

describe('Context tab (TSK-FR-15)', () => {
  it('adds a link, which the app reads first', async () => {
    start()
    expect(await screen.findByText(/No documents yet/)).toBeInTheDocument()
    await userEvent.type(screen.getByRole('textbox', { name: 'Link' }), `${CONF}{Enter}`)
    const item = await screen.findByRole('listitem', { name: 'Manifests API — design' })
    expect(within(item).getByText('CONF')).toBeInTheDocument()
    expect(within(item).getByText('Confluence · shippo.atlassian.net')).toBeInTheDocument()
    expect(within(item).getByText(/Read .* · 12 400 characters/)).toBeInTheDocument()
    expect(calls('POST', '/tasks/1/context/links')[0]?.body).toEqual({ url: CONF })
    expect(screen.getByRole('textbox', { name: 'Link' })).toHaveValue('')
    expect(screen.getByRole('tab', { name: /Context/ })).toHaveTextContent('Context1')
  })

  it('M3-D22: a link that can’t be read is not added, with why', async () => {
    start()
    await userEvent.type(
      await screen.findByRole('textbox', { name: 'Link' }),
      'https://dash.internal/login{Enter}',
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Not added: https://dash.internal/login — web: the page has almost no text',
    )
    expect(screen.getByRole('textbox', { name: 'Link' })).toHaveValue('https://dash.internal/login')
  })

  it('M3-D23: uploads several files; too big or wrong type are listed', async () => {
    // jsdom's FormData and File aren't understood by Node's Request in tests (a browser's
    // are): use Node's own here.
    const multipart =
      '--b\r\nContent-Disposition: form-data; name="f"; filename="x"\r\n\r\nx\r\n--b--\r\n'
    const parsed = await new Response(multipart, {
      headers: { 'content-type': 'multipart/form-data; boundary=b' },
    }).formData()
    vi.stubGlobal('FormData', parsed.constructor)
    const NodeFile = (parsed.get('f') as File).constructor as typeof File
    start()
    const input = await screen.findByLabelText('Files')
    const big = new NodeFile(['x'], 'huge.png', { type: 'image/png' })
    Object.defineProperty(big, 'size', { value: 21_000_000 })
    const files = [
      new NodeFile(['%PDF'], 'Carrier spec v3.pdf', { type: 'application/pdf' }),
      new NodeFile(['MZ'], 'run.exe'),
      big,
    ]
    fireEvent.change(input, { target: { files } })
    const list = await screen.findByRole('listitem', { name: 'Carrier spec v3.pdf' })
    expect(within(list).getByText('Given to the agent as a file')).toBeInTheDocument()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'run.exe — run.exe: only text, markdown, code, PDF and image files',
    )
    expect(alert).toHaveTextContent('huge.png — larger than 20 MB')
    expect(calls('POST', '/context/files').map((c) => c.body)).toEqual([
      { file: 'Carrier spec v3.pdf' },
      { file: 'run.exe' },
    ])
  })

  it('removes a link with Undo, and a file after a second click', async () => {
    start([doc('c1', 'Manifests API — design'), PDF])
    await userEvent.click(
      await screen.findByRole('button', { name: 'Remove Manifests API — design' }),
    )
    await waitFor(() =>
      expect(
        screen.queryByRole('listitem', { name: 'Manifests API — design' }),
      ).not.toBeInTheDocument(),
    )
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }))
    expect(
      await screen.findByRole('listitem', { name: 'Manifests API — design' }),
    ).toBeInTheDocument()
    expect(calls('POST', '/context/links')[0]?.body).toEqual({ url: CONF })

    const remove = screen.getByRole('button', { name: 'Remove Carrier spec v3.pdf' })
    await userEvent.click(remove)
    expect(remove).toHaveTextContent('Remove? Click again')
    expect(calls('DELETE', '/context/p1')).toHaveLength(0)
    await userEvent.click(remove)
    await waitFor(() => expect(calls('DELETE', '/context/p1')).toHaveLength(1))
  })

  it('previews what the agent gets and reads a link again', async () => {
    start([doc('c1', 'Manifests API — design'), PDF])
    const item = await screen.findByRole('listitem', { name: 'Manifests API — design' })
    await userEvent.click(within(item).getByRole('button', { name: 'Preview' }))
    const dialog = screen.getByRole('dialog', { name: 'Manifests API — design' })
    expect(await within(dialog).findByText(/Source: https:\/\/shippo/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(calls('POST', '/context/c1:read')).toHaveLength(1))
    await userEvent.keyboard('{Escape}')

    const pdf = screen.getByRole('listitem', { name: 'Carrier spec v3.pdf' })
    await userEvent.click(within(pdf).getByRole('button', { name: 'Preview' }))
    const shown = screen.getByRole('dialog', { name: 'Carrier spec v3.pdf' })
    expect(
      await within(shown).findByText(/Given to the agent as a file: .* 2.4 MB · 18 pages/),
    ).toBeInTheDocument()
    expect(within(shown).queryByRole('button', { name: 'Read again' })).not.toBeInTheDocument()
  })
})

describe('choosing the context per run (M3-D20)', () => {
  it('sends the ticked documents with Plan this task', async () => {
    start(
      [
        doc('c1', 'Manifests API — design'),
        doc('c2', 'manifestService #412', { kind: 'github', url: PR }),
        PDF,
      ],
      '/tasks/1',
    )
    await userEvent.click(await screen.findByRole('button', { name: /Context: 3 of 3 documents/ }))
    const picker = screen.getByRole('dialog', { name: 'Context for this run' })
    await userEvent.click(within(picker).getByRole('checkbox', { name: 'manifestService #412' }))
    expect(screen.getByRole('button', { name: /Context: 2 of 3 documents/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Plan this task' }))
    await waitFor(() => expect(calls('POST', '/tasks/1:plan')).toHaveLength(1))
    expect(calls('POST', '/tasks/1:plan')[0]?.body).toEqual({ context_ids: ['c1', 'p1'] })
  })

  it('M3-D22: an unreadable link stops the run; Untick and plan leaves it out', async () => {
    start(
      [
        doc('c1', 'Manifests API — design'),
        doc('c2', 'manifestService #412', { kind: 'github', url: PR }),
      ],
      '/tasks/1',
    )
    backend.state.unreadable.add('manifestService #412')
    await userEvent.click(await screen.findByRole('button', { name: 'Plan this task' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("The planner didn't start: 1 ticked document can't be read now")
    await userEvent.click(within(alert).getByRole('button', { name: 'Untick and plan' }))
    await waitFor(() => expect(calls('POST', '/tasks/1:plan')).toHaveLength(2))
    expect(calls('POST', '/tasks/1:plan')[1]?.body).toEqual({ context_ids: ['c1'] })
    expect(await screen.findByRole('region', { name: 'Planner' })).toBeInTheDocument()
  })

  it('without documents it points to the Context tab', async () => {
    start([], '/tasks/1')
    expect(await screen.findByRole('link', { name: 'Add in the Context tab' })).toHaveAttribute(
      'href',
      '/tasks/1?tab=context',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Plan this task' }))
    await waitFor(() => expect(calls('POST', '/tasks/1:plan')[0]?.body).toEqual({}))
  })

  it('helpers', () => {
    expect(chosenIds([], new Set())).toBeUndefined()
    expect(chosenIds([doc('a', 'A'), doc('b', 'B')], new Set(['a']))).toEqual(['b'])
    expect(readLine(PDF)).toBe('Given to the agent as a file')
  })
})
