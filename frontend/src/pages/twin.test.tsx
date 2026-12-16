import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { TwinRun } from '../lib/twin'
import { TwinTest } from './TwinTest'

const run = (over: Partial<TwinRun> = {}): TwinRun => ({
  id: 5,
  status: 'ready',
  n_items: 2,
  answered: 0,
  fooled: 0,
  fooled_rate: null,
  auto_meaning: 0.7,
  auto_style: 0.8,
  auto_facts: 1,
  auto_score: 0.8,
  twin_score: 80,
  model: 'local:qwen',
  error: null,
  progress: 1,
  next: { item_id: 11, question: 'What do you like about night shifts?', answers: ['Mine A', 'Twin B'], left: 2 },
  ...over,
})

function mockApi() {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push([method, url, init?.body ? JSON.parse(String(init.body)) : null])
      let body: unknown = { initialized: true, unlocked: false }
      if (url === '/api/twin/summary')
        body = {
          score: 62,
          fooled_rate: 0.3,
          last_test: '2026-12-01',
          due: true,
          open_run: { id: 5, status: 'ready' },
          eval_examples: 4,
          approved_examples: 40,
          can_start: true,
          history: [
            {
              id: 4,
              created_at: '2026-12-01T10:00:00',
              finished_at: '2026-12-01T10:05:00',
              twin_score: 62,
              auto_score: 0.7,
              fooled_rate: 0.3,
              answered: 3,
              n_items: 3,
            },
          ],
        }
      else if (url === '/api/twin/runs/5') body = run()
      else if (url === '/api/twin/runs/5/pick')
        body = {
          fooled: true,
          real_index: 0,
          done: false,
          run: run({ answered: 1, fooled: 1 }),
          next: { item_id: 12, question: 'How do you relax?', answers: ['Twin C', 'Mine D'], left: 1 },
        }
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  return calls
}

describe('twin test', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a blind pair, reveals after a pick, and moves on', async () => {
    const calls = mockApi()
    render(
      <AppProvider>
        <TwinTest />
      </AppProvider>,
    )
    expect(await screen.findByText('What do you like about night shifts?')).toBeInTheDocument()
    expect(screen.queryByText('Yours')).not.toBeInTheDocument() // nothing revealed before picking
    fireEvent.keyDown(window, { key: '2' })
    expect(await screen.findByText(/Fooled!/)).toBeInTheDocument()
    expect(screen.getByText('Yours')).toBeInTheDocument()
    expect(calls.find(([, u]) => u === '/api/twin/runs/5/pick')![2]).toEqual({ item_id: 11, choice: 1 })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(screen.getByText('How do you relax?')).toBeInTheDocument())
    expect(screen.getByText('Show as table')).toBeInTheDocument() // the score chart has a table view
  })
})
