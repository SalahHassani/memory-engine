import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Vault } from './Vault'
import { Growth } from './Growth'

function mockApi(routes: Record<string, unknown>) {
  const sent: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push(key)
      const hit = Object.keys(routes).find((k) => key.startsWith(k))
      return new Response(JSON.stringify(hit ? routes[hit] : {}))
    }),
  )
  return sent
}

describe('UX audit group B', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('Vault: delete waits for undo, then runs', async () => {
    const media = { id: 'm1', kind: 'voice', created_at: '2026-12-01T10:00:00Z', sha256: 'ab'.repeat(32), duration: 12 }
    const sent = mockApi({ 'GET /api/vault': [media], 'GET /api/vault/m1': {} })
    render(
      <AppProvider>
        <Vault />
      </AppProvider>,
    )
    const del = await screen.findByText('Delete')
    vi.useFakeTimers({ shouldAdvanceTime: true })
    fireEvent.click(del)
    expect(screen.queryByText('Delete')).toBeNull()
    fireEvent.click(screen.getByText('Undo'))
    expect(screen.getByText('Delete')).toBeTruthy()
    fireEvent.click(screen.getByText('Delete'))
    await act(async () => vi.advanceTimersByTime(7000))
    expect(sent).toContain('DELETE /api/vault/m1')
  })

  it('Growth: a friendly empty state', async () => {
    mockApi({ 'GET /api/daily/reports': [], 'GET /api/twin': null })
    render(
      <AppProvider>
        <Growth />
      </AppProvider>,
    )
    expect(await screen.findByRole('status')).toBeTruthy()
  })
})
