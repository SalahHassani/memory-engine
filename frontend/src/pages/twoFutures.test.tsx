import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { TwoFutures } from '../components/TwoFutures'
import { DecisionFollowups } from '../components/DecisionFollowups'

type Call = [string, string, Record<string, unknown> | null]

const result = {
  question: 'Stay in Munich or move to Hamburg?',
  options: ['Stay in Munich', 'Move to Hamburg'],
  futures: [
    { option: 'Stay in Munich', went_well: 'I imagine the team became family.', was_hard: 'Rent.', advice: 'Ask.' },
    { option: 'Move to Hamburg', went_well: 'Harbour walks.', was_hard: 'Lonely at first.', advice: 'Visit twice.' },
  ],
  summary: { values: ['Munich: stability'], risks: ['Hamburg: loneliness'], find_out_first: ['Salary'] },
  gut_question: 'What does your gut say?',
}

function mockApi(extra: Record<string, unknown> = {}) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      let out: unknown = extra[url] ?? {}
      if (url === '/api/decisions' && method === 'GET')
        out = { decisions: [], patterns: { available: false, checked: 0, needed: 5 } }
      if (url === '/api/decisions/two-futures') out = result
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  return calls
}

describe('Two Futures', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows one future self per option, a summary with the gut question, and saves the decision', async () => {
    const calls = mockApi()
    render(
      <AppProvider>
        <TwoFutures />
      </AppProvider>,
    )
    fireEvent.change(screen.getByLabelText('What are you deciding?'), { target: { value: result.question } })
    fireEvent.change(screen.getByLabelText('Option 1'), { target: { value: 'Stay in Munich' } })
    fireEvent.change(screen.getByLabelText('Option 2'), { target: { value: 'Move to Hamburg' } })
    fireEvent.click(screen.getByText('Meet both future selves'))
    expect(await screen.findByText('What does your gut say?')).toBeTruthy()
    expect(screen.getByRole('article', { name: 'Stay in Munich' })).toBeTruthy()
    expect(screen.getByRole('article', { name: 'Move to Hamburg' })).toBeTruthy()
    expect(screen.queryByText(/you should choose/i)).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: 'Move to Hamburg' }))
    fireEvent.click(screen.getByText('Save to decision journal'))
    await screen.findByRole('status')
    const save = calls.find(([m, u]) => m === 'POST' && u === '/api/decisions')
    expect(save?.[2]).toMatchObject({ chosen: 'Move to Hamburg', options: result.options, confidence: 50 })
  })

  it('asks how a due decision turned out', async () => {
    const calls = mockApi({
      '/api/decisions/followups/due': {
        followups: [
          { id: 4, decision_id: 1, due_at: '2026-01-01', question: 'Munich or Hamburg?', chosen: 'Move to Hamburg' },
        ],
      },
    })
    render(
      <AppProvider>
        <DecisionFollowups />
      </AppProvider>,
    )
    expect(await screen.findByText(/You chose “Move to Hamburg”/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('How it turned out'), { target: { value: 'Good so far' } })
    fireEvent.click(screen.getByText('Save answer'))
    await waitFor(() => expect(screen.queryByText(/You chose/)).toBeNull())
    const ans = calls.find(([m, u]) => m === 'POST' && u === '/api/decisions/followups/4')
    expect(ans?.[2]).toEqual({ outcome: 'Good so far', matched_expectation: 0.5 })
  })
})
