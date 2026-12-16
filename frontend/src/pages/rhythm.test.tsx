import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { DailyRhythm, rhythmSlot } from '../components/DailyRhythm'
import { WeeklyReview } from '../components/WeeklyReview'

type Call = [string, string, Record<string, unknown> | null]

function mockApi(routes: Record<string, unknown>) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      return new Response(JSON.stringify(routes[`${method} ${url}`] ?? {}), { status: 200 })
    }),
  )
  return calls
}

const at = (h: number) => new Date(2026, 11, 16, h, 0)

describe('Daily and weekly rhythm', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('picks the card by time of day', () => {
    expect(rhythmSlot(8)).toBe('morning')
    expect(rhythmSlot(14)).toBeNull()
    expect(rhythmSlot(20)).toBe('evening')
  })

  it('morning check-in shows goal steps and saves the answer', async () => {
    const calls = mockApi({
      'GET /api/daily/morning': {
        question: 'What’s the one thing you want to get done today?',
        goal_steps: [{ goal: 'Reach German B2', next_step: 'Book the telc exam' }],
        yesterday: null,
        done: false,
      },
    })
    render(
      <AppProvider>
        <DailyRhythm now={at(8)} />
      </AppProvider>,
    )
    expect(await screen.findByText('Book the telc exam')).toBeTruthy()
    fireEvent.change(screen.getByLabelText(/one thing you want/), { target: { value: 'Vocab list' } })
    fireEvent.click(screen.getByText('Save'))
    await screen.findByRole('status')
    expect(calls.find(([m, u]) => m === 'POST' && u === '/api/daily/checkin')?.[2]).toEqual({ text: 'Vocab list' })
  })

  it('evening reflection sends answers and shows the one-line summary', async () => {
    const calls = mockApi({
      'GET /api/daily/evening': { questions: ['How did the vocab go?', 'Best moment?'], done: false },
      'POST /api/daily/reflection': { summary: 'Saved 1 reflections. 0 new things to confirm. Streak: 3 days.' },
    })
    render(
      <AppProvider>
        <DailyRhythm now={at(20)} />
      </AppProvider>,
    )
    fireEvent.change(await screen.findByLabelText('How did the vocab go?'), { target: { value: 'Half done' } })
    fireEvent.click(screen.getByText('Finish and process today'))
    expect((await screen.findByRole('status')).textContent).toContain('Streak: 3 days')
    const body = calls.find(([m, u]) => m === 'POST' && u === '/api/daily/reflection')?.[2]
    expect(body).toEqual({
      answers: [
        { question: 'How did the vocab go?', answer: 'Half done' },
        { question: 'Best moment?', answer: '' },
      ],
    })
  })

  it('weekly review asks the Future Me question and saves the answer', async () => {
    const week = {
      week_start: '2026-12-14',
      week_end: '2026-12-20',
      highlights: ['Started the vocab list'],
      goals: [],
      mood_trend: [],
      top_memories: [],
      facts_waiting: 2,
      examples_waiting: 5,
      twin_test_due: true,
      question: 'What do you want next week to look like?',
    }
    const calls = mockApi({ 'GET /api/daily/weekly/reports': [], 'GET /api/daily/weekly': week })
    render(
      <AppProvider>
        <WeeklyReview />
      </AppProvider>,
    )
    fireEvent.click(await screen.findByText('Start this week’s review'))
    fireEvent.change(await screen.findByLabelText(/next week to look like/), { target: { value: 'More walks' } })
    fireEvent.click(screen.getByText('Save weekly review'))
    await vi.waitFor(() =>
      expect(calls.find(([m, u]) => m === 'POST' && u === '/api/daily/weekly')?.[2]).toEqual({ answer: 'More walks' }),
    )
  })
})
