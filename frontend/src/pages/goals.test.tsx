import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Goals } from './Goals'

type Call = [string, string, Record<string, unknown> | null]

const goal = {
  id: 3,
  title: 'Reach German B2',
  why: 'So I can work as a nurse here',
  area: 'learning',
  target_date: '2027-06-30',
  status: 'active',
  next_step: 'Book the telc exam',
  source_fact_id: null,
  links: [{ entry_id: 11, status: 'suggested', score: 0.9, created_at: '2026-12-15T10:00:00', preview: 'Vocab again' }],
  progress: { linked_entries: 0, suggested_links: 1, last_activity: null },
}

function mockApi(suggestions: unknown[]) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      let out: unknown = {}
      if (url === '/api/goals') out = { goals: [goal] }
      if (url === '/api/goals/suggestions') out = suggestions
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  return calls
}

describe('Goals screen', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows goals with status, next step and a suggested link to confirm or unlink', async () => {
    const calls = mockApi([])
    render(
      <AppProvider>
        <Goals />
      </AppProvider>,
    )
    expect(await screen.findByText('Reach German B2')).toBeInTheDocument()
    expect(screen.getByText('Book the telc exam')).toBeInTheDocument()
    fireEvent.click(screen.getByText(/Linked entries \(1\)/))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    await waitFor(() => expect(calls).toContainEqual(['PUT', '/api/goals/3/links/11', { status: 'confirmed' }]))
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'paused' } })
    await waitFor(() => expect(calls).toContainEqual(['PATCH', '/api/goals/3', { status: 'paused' }]))
  })

  it('a goal suggestion is only saved when I press "Make it a goal"', async () => {
    const calls = mockApi([{ fact_id: 8, title: 'Learn German for B2', mentions: 4, area: 'other' }])
    render(
      <AppProvider>
        <Goals />
      </AppProvider>,
    )
    expect(await screen.findByText(/mentioned “Learn German for B2” 4 times/)).toBeInTheDocument()
    expect(calls.some(([m]) => m === 'POST')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Make it a goal' }))
    await waitFor(() => expect(calls).toContainEqual(['POST', '/api/goals/suggestions/8/accept', {}]))
  })

  it('adds a new goal', async () => {
    const calls = mockApi([])
    render(
      <AppProvider>
        <Goals />
      </AppProvider>,
    )
    await screen.findByText('Reach German B2')
    const form = screen.getByRole('form', { name: 'New goal' })
    fireEvent.change(form.querySelector('input')!, { target: { value: 'Run 10 km' } })
    fireEvent.submit(form)
    await waitFor(() =>
      expect(calls.find(([m, u]) => m === 'POST' && u === '/api/goals')?.[2]).toMatchObject({
        title: 'Run 10 km',
        target_date: null,
      }),
    )
  })
})
