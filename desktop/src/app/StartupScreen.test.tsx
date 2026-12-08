import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { StartupStatus } from '@/shared/bridge'

import { StartupScreen } from './StartupScreen'

function renderStatus(status: StartupStatus) {
  const onRetry = vi.fn()
  const onOpenLink = vi.fn()
  render(<StartupScreen status={status} onRetry={onRetry} onOpenLink={onOpenLink} />)
  return { onRetry, onOpenLink }
}

describe('StartupScreen', () => {
  it('shows finished, current and pending steps', () => {
    renderStatus({ state: 'starting', step: 'starting-database', detail: 'waiting for Postgres' })

    const steps = screen.getByRole('list', { name: 'Startup progress' })
    expect(steps).toHaveTextContent('Starting the database · waiting for Postgres')
    expect(screen.getAllByLabelText('done')).toHaveLength(2)
    expect(screen.getAllByLabelText('in progress')).toHaveLength(1)
    expect(screen.getAllByLabelText('pending')).toHaveLength(1)
  })

  it('links to Docker Desktop when Docker is missing', async () => {
    const { onOpenLink, onRetry } = renderStatus({ state: 'docker-not-installed' })

    await userEvent.click(screen.getByRole('button', { name: 'Get Docker Desktop' }))
    await userEvent.click(screen.getByRole('button', { name: /try again/i }))

    expect(onOpenLink).toHaveBeenCalledWith('https://www.docker.com/products/docker-desktop/')
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('asks to start Docker when it is not running', () => {
    renderStatus({ state: 'docker-not-running' })

    expect(screen.getByRole('alert')).toHaveTextContent('Docker is not running')
  })

  it('shows the failure message and lets the user retry', async () => {
    const { onRetry } = renderStatus({
      state: 'failed',
      message: 'The backend exited during startup',
    })

    expect(screen.getByRole('alert')).toHaveTextContent('The backend exited during startup')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })
})
