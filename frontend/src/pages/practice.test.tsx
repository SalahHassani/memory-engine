import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Practice } from './Practice'
import type { PracticeItem, PracticeToday } from '../lib/collect'

const item: PracticeItem = {
  id: 4,
  scenario_id: 1,
  channel: 'whatsapp',
  channel_label: 'WhatsApp',
  sender: 'A close friend',
  message: 'can we move dinner to next week??',
  status: 'open',
  reply: null,
}

describe('Writing Practice', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('sends my reply and reloads the day', async () => {
    let today: PracticeToday = { day: '2026-12-16', items: [item], stats: { answered: 0, words: 0 } }
    const sent: [string, unknown][] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const key = `${init?.method ?? 'GET'} ${url}`
        sent.push([key, typeof init?.body === 'string' ? JSON.parse(init.body) : null])
        if (key === 'POST /api/practice/4/reply') {
          today = {
            ...today,
            items: [{ ...item, status: 'answered', reply: 'Sure, Tuesday?' }],
            stats: { answered: 1, words: 2 },
          }
          return new Response(JSON.stringify({ ok: true }))
        }
        if (key === 'GET /api/practice/today') return new Response(JSON.stringify(today))
        return new Response(JSON.stringify({ unlocked: false }))
      }),
    )
    render(
      <AppProvider>
        <Practice />
      </AppProvider>,
    )
    await screen.findByText(item.message)
    expect(screen.getByText('0 of 1 done today', { exact: false })).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your reply'), { target: { value: 'Sure, Tuesday?' } })
    fireEvent.click(screen.getByText('Save reply'))
    await screen.findByText(/Done for today/)
    expect(screen.getByText('Sure, Tuesday?')).toBeTruthy()
    expect(sent).toContainEqual(['POST /api/practice/4/reply', { reply: 'Sure, Tuesday?' }])
  })

  it('shows an empty state', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ day: 'x', items: [], stats: { answered: 0, words: 0 } }))),
    )
    render(
      <AppProvider>
        <Practice />
      </AppProvider>,
    )
    await waitFor(() => expect(screen.getByText(/No new messages today/)).toBeTruthy())
  })
})
