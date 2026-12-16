import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { Coverage, Question } from '../lib/interview'
import { CoverageMap, Session } from './Interview'

const q = (id: number, text: string): Question => ({
  id,
  area: 'decisions',
  text,
  language: 'en',
  source: 'bank',
  answered_at: null,
  skipped: 0,
  entry_id: null,
})

function mockApi(questions: Question[]) {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push([method, url, init?.body ? JSON.parse(String(init.body)) : null])
      let body: unknown = { initialized: true, unlocked: false }
      if (url === '/api/interview/start') body = { questions }
      else if (url.startsWith('/api/interview/questions/')) body = { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  return calls
}

describe('interview', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('asks one question at a time, saves answers and skips', async () => {
    const calls = mockApi([q(1, 'What is a decision you are proud of?'), q(2, 'What made you laugh this week?')])
    const onAnswered = vi.fn()
    render(
      <AppProvider>
        <Session onAnswered={onAnswered} />
      </AppProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: /start interview/i }))
    expect(await screen.findByText('What is a decision you are proud of?')).toBeInTheDocument()
    expect(screen.getByText('Question 1 of 2')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText(/own words/i), { target: { value: 'Moving to Leipzig.' } })
    fireEvent.click(screen.getByRole('button', { name: /save answer/i }))
    expect(await screen.findByText('What made you laugh this week?')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /skip/i }))
    expect(await screen.findByText(/1 answers saved/i)).toBeInTheDocument()
    const posts = calls.filter(([m]) => m === 'POST')
    expect(posts.map(([, u]) => u)).toEqual([
      '/api/interview/start',
      '/api/interview/questions/1/answer',
      '/api/interview/questions/2/skip',
    ])
    expect(posts[1][2]).toEqual({ text: 'Moving to Leipzig.', kind: 'reflection', sensitivity: 'normal' })
    await waitFor(() => expect(onAnswered).toHaveBeenCalledTimes(1))
  })

  it('shows weak areas on the coverage map with a text label, not just a glow', async () => {
    mockApi([])
    const cov: Coverage = {
      target_per_area: 71,
      weakest: ['humor'],
      areas: [
        { area: 'work', label: 'Work', approved: 40, pending: 2, level: 0.56, weak: false },
        { area: 'humor', label: 'Humor', approved: 0, pending: 0, level: 0, weak: true },
      ],
    }
    const { container } = render(
      <AppProvider>
        <CoverageMap cov={cov} />
      </AppProvider>,
    )
    expect(await screen.findByText(/Weakest area: Humor/)).toBeInTheDocument()
    expect(container.querySelectorAll('[data-weak]')).toHaveLength(1)
    expect(screen.getAllByText(/needs stories/)).toHaveLength(1)
    expect(screen.getByText('2 to review')).toBeInTheDocument()
  })
})
