import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Journal } from './Journal'
import { Memory } from './Memory'
import { applyTheme, getTheme, setTheme } from '../lib/theme'
import type { Entry, Fact } from '../lib/api'

function mockApi(routes: Record<string, unknown>) {
  const sent: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push(key)
      const hit = Object.keys(routes).find((k) => key.startsWith(k))
      return new Response(JSON.stringify(hit ? routes[hit] : { ok: true }))
    }),
  )
  return sent
}

const entry = (id: number, text: string): Entry => ({
  id,
  created_at: '2026-12-16T10:00:00Z',
  kind: 'text',
  text,
  mood: null,
  media_id: null,
  status: 'processed',
  sensitivity: 'normal',
  tags: [],
})
const fact = (id: number, object: string, status = 'confirmed'): Fact =>
  ({
    id,
    subject: 'me',
    relation: 'lives_in',
    object,
    topic: 'places',
    confidence: 0.9,
    status,
    sensitivity: 'normal',
    created_at: '2026-11-02T10:00:00Z',
    valid_from: null,
    valid_to: null,
    source: null,
  }) as unknown as Fact

describe('UX audit group A', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.useRealTimers()
    localStorage.clear()
  })

  it('Journal: filters go to the server, delete waits for undo', async () => {
    const sent = mockApi({
      'GET /api/entries?': [entry(1, 'Night shift again.')],
      'GET /api/entries-on-this-day': { entries: [] },
      'GET /api/quality': { items: [], pairs: [] },
    })
    render(
      <AppProvider>
        <Journal />
      </AppProvider>,
    )
    await screen.findByText('Night shift again.')
    fireEvent.change(screen.getByLabelText('Source'), { target: { value: 'voice' } })
    await waitFor(() => expect(sent.some((k) => k.includes('source=voice'))).toBe(true))
    vi.useFakeTimers({ shouldAdvanceTime: true })
    fireEvent.click(screen.getByText('Delete'))
    expect(screen.queryByText('Night shift again.')).toBeNull()
    fireEvent.click(screen.getByText('Undo'))
    expect(screen.getByText('Night shift again.')).toBeTruthy()
    await act(async () => vi.advanceTimersByTime(7000))
    expect(sent.some((k) => k.startsWith('DELETE'))).toBe(false)
  })

  it('Memory: merge duplicate facts and a timeline view', async () => {
    const sent = mockApi({
      'GET /api/facts?': [fact(1, 'Leipzig'), fact(2, 'Leipzig, Germany', 'suggested')],
      'GET /api/facts-duplicates': { pairs: [{ keep: fact(1, 'Leipzig'), remove: fact(2, 'Leipzig, Germany') }] },
      'POST /api/facts-merge': { keep_status: 'confirmed', remove_status: 'suggested' },
      'GET /api/style': null,
    })
    render(
      <AppProvider>
        <Memory />
      </AppProvider>,
    )
    await screen.findByText(/same fact/)
    fireEvent.click(screen.getByText('Merge'))
    await waitFor(() => expect(sent).toContain('POST /api/facts-merge'))
    fireEvent.click(screen.getByRole('tab', { name: 'Timeline' }))
    expect(screen.getByText('November 2026')).toBeTruthy()
  })

  it('theme follows the system and can be overridden', () => {
    expect(getTheme()).toBe('system')
    setTheme('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    setTheme('system')
    applyTheme()
    expect(['light', 'dark']).toContain(document.documentElement.dataset.theme)
    expect(localStorage.getItem('me.theme')).toBeNull()
  })
})
