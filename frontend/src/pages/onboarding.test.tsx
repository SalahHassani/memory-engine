import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Onboarding } from './Onboarding'
import { TodayPanel } from '../components/TodayPanel'
import { SearchPalette } from '../components/SearchPalette'

function mockApi(routes: Record<string, unknown>) {
  const sent: [string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push([key, typeof init?.body === 'string' ? JSON.parse(init.body) : null])
      return new Response(JSON.stringify(routes[key] ?? { ok: true }))
    }),
  )
  return sent
}

const wrap = (n: React.ReactNode) => render(<AppProvider>{n}</AppProvider>)
const card = (id: number) => ({
  id,
  kind: 'statement',
  text: `Statement ${id}`,
  option_a: null,
  option_b: null,
  area: 'values',
  language: 'en',
  origin: 'bank',
})

describe('Onboarding, Today and search', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    window.location.hash = ''
  })

  it('walks the 3-minute tour and counts what the twin learned', async () => {
    const sent = mockApi({
      'GET /api/opinions/deck': { cards: [1, 2, 3, 4, 5, 6].map(card) },
      'GET /api/daily-question': {
        question: { id: 9, text: 'What made you smile today?', area: 'humor', area_label: 'Humor', status: 'open' },
      },
      'POST /api/daily-question/9/answer': { follow_up: null },
    })
    const onDone = vi.fn()
    wrap(<Onboarding onDone={onDone} />)
    fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Alex' } })
    fireEvent.click(screen.getByText('Next'))
    await screen.findByText('Your first voice note')
    expect(sent.find((x) => x[0] === 'PATCH /api/settings')?.[1]).toMatchObject({ user_name: 'Alex', language: 'en' })
    fireEvent.change(screen.getByLabelText('Or type it instead'), { target: { value: 'Long shift, calm night.' } })
    fireEvent.click(screen.getByText('Save'))
    for (let i = 1; i <= 5; i++) {
      await screen.findByText(`Statement ${i}`)
      fireEvent.click(screen.getByText(/👍/))
    }
    await screen.findByText('What made you smile today?')
    expect(screen.queryByText('Statement 6')).toBeNull()
    fireEvent.change(screen.getByLabelText('What made you smile today?'), { target: { value: 'My cat.' } })
    fireEvent.click(screen.getByRole('button', { name: /save|answer/i }))
    await screen.findByText('Your twin learned 7 things about you.')
    fireEvent.click(screen.getByText('Go to Home'))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(sent).toContainEqual(['PATCH /api/settings', { onboarding_done: true }])
  })

  it('Today panel suggests one 2-minute activity', async () => {
    mockApi({
      'GET /api/daily/today-panel': {
        day: '2026-12-16',
        captures: 3,
        streak: 4,
        suggestion: { kind: 'review', n: 10 },
      },
      'GET /api/daily-question': { question: null },
    })
    wrap(<TodayPanel />)
    await screen.findByText('3 captured today')
    expect(screen.getByText(/4-day streak/)).toBeTruthy()
    fireEvent.click(screen.getByText(/review 10 examples/))
    expect(window.location.hash).toBe('#/dataset')
  })

  it('Ctrl+K searches everything and Enter opens the page', async () => {
    mockApi({
      'GET /api/search/all?q=bike': {
        query: 'bike',
        groups: {
          entries: [{ id: 'entry:1', text: 'New bike for the commute', date: '2026-12-01' }],
          goals: [{ id: 2, text: 'Ride the bike to work', date: '2026-12-02' }],
        },
      },
    })
    wrap(<SearchPalette />)
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    const box = await screen.findByRole('combobox')
    fireEvent.change(box, { target: { value: 'bike' } })
    await screen.findByText('Ride the bike to work', {}, { timeout: 2000 })
    fireEvent.keyDown(box, { key: 'ArrowDown' })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(window.location.hash).toBe('#/goals')
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
