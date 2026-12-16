import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { Readiness } from '../lib/models'
import { MyModel } from './MyModel'

const readiness = (over: Partial<Readiness> = {}): Readiness => ({
  verdict: { level: 'amber', text: 'Ready for a trial, better at 1,000.', key: 'trial', days: null },
  checks: [
    { id: 'size', status: 'amber', text: 'x', key: 'size.amber', n: 420 },
    { id: 'eval', status: 'green', text: 'x', key: 'eval.green', n: 55 },
    { id: 'languages', status: 'amber', text: 'x', key: 'languages.amber', weak: ['fr'] },
    { id: 'claude', status: 'amber', text: 'x', key: 'claude.amber', excluded: 61 },
  ],
  counts: {
    train: 420,
    eval: 55,
    excluded_claude: 61,
    by_type: { opinion: 300, story: 175 },
    by_topic: { work: 200, family: 275 },
    by_language: { en: 300, de: 175 },
  },
  pace_per_day: 4.2,
  thresholds: { trial: 300, recommended: 1000, eval: 50 },
  estimate: {
    train_tokens: 100000,
    local_gpu: { minutes: 20, cost_eur: 0 },
    rented_gpu: { minutes: 30, cost_eur: 0.5 },
    cpu_trial: { minutes: [15, 40], cost_eur: 0, note: '' },
  },
  include_claude: false,
  terms_note: '',
  ...over,
})

function mockApi(r: Readiness) {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push([method, url, init?.body ? JSON.parse(String(init.body)) : null])
      const out = url === '/api/models/readiness' ? r : { initialized: true, unlocked: false }
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  return calls
}

describe('My Model readiness', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows the honest verdict, the checks and the estimate', async () => {
    mockApi(readiness())
    render(
      <AppProvider>
        <MyModel />
      </AppProvider>,
    )
    expect((await screen.findByTestId('verdict')).textContent).toBe('Ready for a trial, better at 1,000.')
    expect(screen.getByText('420 approved training examples: enough for a trial, better at 1,000.')).toBeTruthy()
    expect(screen.getByText('Fewer than 50 examples in fr: the model will be weak there.')).toBeTruthy()
    expect(screen.getByText(/61 Claude-written example\(s\) left out/)).toBeTruthy()
    expect(screen.getByText('~€0.50')).toBeTruthy()
  })

  it('says how many days are left and toggles the Claude-example setting', async () => {
    const calls = mockApi(readiness({ verdict: { level: 'red', text: 'x', key: 'days', days: 12 } }))
    render(
      <AppProvider>
        <MyModel />
      </AppProvider>,
    )
    expect((await screen.findByTestId('verdict')).textContent).toBe('Not yet: about 12 more days at your current pace.')
    const box = screen.getByLabelText(/Also train on examples written by Claude/) as HTMLInputElement
    expect(box.checked).toBe(false)
    fireEvent.click(box)
    await waitFor(() =>
      expect(calls).toContainEqual(['PATCH', '/api/settings', { train_include_claude_examples: true }]),
    )
  })
})
