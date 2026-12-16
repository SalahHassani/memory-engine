import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Opinions } from './Opinions'
import { DailyQuestion } from '../components/DailyQuestion'
import { keyToAnswer, type OpinionCard, type Profile } from '../lib/collect'

function mockApi(routes: Record<string, unknown>) {
  const sent: [string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push([key, typeof init?.body === 'string' ? JSON.parse(init.body) : null])
      return new Response(JSON.stringify(routes[key] ?? { unlocked: false }))
    }),
  )
  return sent
}

const statement: OpinionCard = {
  id: 1,
  kind: 'statement',
  text: 'Rules are there to be broken.',
  option_a: null,
  option_b: null,
  area: 'values',
  language: 'en',
  origin: 'bank',
}
const choice: OpinionCard = {
  ...statement,
  id: 2,
  kind: 'choice',
  text: 'Tea or coffee?',
  option_a: 'Tea',
  option_b: 'Coffee',
}

describe('Opinion Cards', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('maps arrow keys to answers', () => {
    expect(keyToAnswer(statement, 'ArrowRight')).toBe('agree')
    expect(keyToAnswer(statement, 'ArrowLeft')).toBe('disagree')
    expect(keyToAnswer(choice, 'ArrowLeft')).toBe('a')
    expect(keyToAnswer(choice, 'ArrowDown')).toBe('skip')
    expect(keyToAnswer(choice, 'x')).toBeNull()
  })

  it('plays a round: tap, tap with a why, keyboard, summary', async () => {
    const sent = mockApi({ 'GET /api/opinions/deck': { cards: [statement, choice, { ...statement, id: 3 }] } })
    render(
      <AppProvider>
        <Opinions />
      </AppProvider>,
    )
    fireEvent.click(screen.getByText(/Start 2 minutes/))
    await screen.findByText('Rules are there to be broken.')
    fireEvent.click(screen.getByText(/Agree/))
    await screen.findByText('Tea or coffee?')
    fireEvent.change(screen.getByLabelText(/Why\?/), { target: { value: 'Coffee keeps me human in the morning' } })
    fireEvent.click(screen.getByText('Coffee'))
    await waitFor(() => expect(screen.getByText('Card 3 of 3')).toBeTruthy())
    fireEvent.keyDown(window, { key: 'ArrowDown' })
    await screen.findByText(/2 cards answered, 1 with a why/)
    expect(sent).toContainEqual(['POST /api/opinions/cards/1/answer', { answer: 'agree', why: null }])
    expect(sent).toContainEqual([
      'POST /api/opinions/cards/2/answer',
      { answer: 'b', why: 'Coffee keeps me human in the morning' },
    ])
    expect(sent).toContainEqual(['POST /api/opinions/cards/3/answer', { answer: 'skip', why: null }])
  })

  it('edits and removes profile items with undo', async () => {
    const item = {
      card_id: 2,
      area: 'daily_life',
      area_label: 'Daily life',
      kind: 'choice' as const,
      text: 'Tea or coffee?',
      option_a: 'Tea',
      option_b: 'Coffee',
      answer: 'b' as const,
      label: 'Coffee',
      why: 'Mornings.',
    }
    const full: Profile = {
      version: 3,
      updated_at: '2026-12-16T10:00:00Z',
      count: 1,
      areas: [{ area: 'daily_life', label: 'Daily life', items: [item] }],
    }
    const empty: Profile = { ...full, version: 4, count: 0, areas: [] }
    const sent = mockApi({ 'GET /api/opinions/profile': full, 'PUT /api/opinions/profile/2': empty })
    render(
      <AppProvider>
        <Opinions />
      </AppProvider>,
    )
    fireEvent.click(screen.getByRole('tab', { name: 'My values' }))
    await screen.findByText('“Mornings.”')
    expect(screen.getByRole('button', { name: 'Coffee' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(screen.getByText('Remove'))
    await screen.findByText(/Removed/)
    fireEvent.click(screen.getByText('Undo'))
    await waitFor(() => expect(sent.filter(([k]) => k === 'PUT /api/opinions/profile/2')).toHaveLength(2))
    expect(sent.at(-1)).toEqual(['PUT /api/opinions/profile/2', { answer: 'b' }])
  })
})

describe('Daily Question', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('answers today’s question', async () => {
    const q = {
      id: 5,
      day: '2026-12-16',
      area: 'childhood',
      area_label: 'Childhood stories',
      language: 'en',
      text: "What's a smell that takes you back to childhood?",
      source: 'bank',
      entry_id: null,
      status: 'open',
    }
    const sent = mockApi({ 'GET /api/daily-question': { question: q }, 'POST /api/daily-question/5/answer': {} })
    render(
      <AppProvider>
        <DailyQuestion />
      </AppProvider>,
    )
    await screen.findByText(q.text)
    fireEvent.change(screen.getByLabelText(q.text), { target: { value: 'Fresh bread.' } })
    fireEvent.click(screen.getByText('Save answer'))
    await screen.findByText(/Got it/)
    expect(sent).toContainEqual(['POST /api/daily-question/5/answer', { text: 'Fresh bread.' }])
  })

  it('stays hidden when there is no question', async () => {
    mockApi({ 'GET /api/daily-question': { question: null } })
    const { container } = render(
      <AppProvider>
        <DailyQuestion />
      </AppProvider>,
    )
    await waitFor(() => expect(container.textContent).toBe(''))
  })
})
