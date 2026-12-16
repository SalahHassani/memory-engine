import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { People } from './People'
import { Contradictions } from '../components/Contradictions'
import { DailyQuestion } from '../components/DailyQuestion'
import type { Person } from '../lib/collect'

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

const mia: Person = {
  id: 1,
  role: 'sister',
  display_name: 'Mia',
  notes: '',
  source: 'facts',
  mentions: 3,
  asked_at: null,
}

describe('People map', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('asks about one person, adds someone, removes with undo', async () => {
    const sent = mockApi({
      'GET /api/people': { people: [mia] },
      'GET /api/people/next-question': { next: { person: mia, question: 'Tell me about Mia, your sister.' } },
    })
    render(
      <AppProvider>
        <People />
      </AppProvider>,
    )
    await screen.findByText('Tell me about Mia, your sister.')
    expect(screen.getByText('mentioned in 3 entries')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Tell me about Mia, your sister.'), { target: { value: 'Older, funny.' } })
    fireEvent.click(screen.getAllByText('Save')[0])
    await waitFor(() => expect(sent).toContainEqual(['POST /api/people/1/answer', { text: 'Older, funny.' }]))
    fireEvent.change(screen.getByLabelText('Name (stays local)'), { target: { value: 'Jonas' } })
    fireEvent.change(screen.getAllByLabelText('Role').at(-1)!, { target: { value: 'friend' } })
    fireEvent.click(screen.getByText('Add'))
    await waitFor(() =>
      expect(sent).toContainEqual(['POST /api/people', { display_name: 'Jonas', role: 'friend', notes: '' }]),
    )
    fireEvent.click(screen.getByText('Remove'))
    await screen.findByText('Mia removed from the map.')
    fireEvent.click(screen.getByText('Undo'))
    await waitFor(() => expect(sent).toContainEqual(['POST /api/people/1/restore', {}]))
  })
})

describe('Contradictions and follow-ups', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('asks kindly and sends my words', async () => {
    const q = 'In March you said you live in Leipzig. Now you said you live in Berlin. Did something change?'
    const sent = mockApi({ 'GET /api/contradictions': { items: [{ id: 9, kind: 'single_value', question: q }] } })
    render(
      <AppProvider>
        <Contradictions />
      </AppProvider>,
    )
    await screen.findByText(q)
    fireEvent.change(screen.getByLabelText(q), { target: { value: 'I moved in May.' } })
    fireEvent.click(screen.getByText('Yes, it changed'))
    await screen.findByText(/updated its memory/)
    expect(sent).toContainEqual(['POST /api/contradictions/9', { outcome: 'changed', answer: 'I moved in May.' }])
  })

  it('daily question goes deeper on a short answer', async () => {
    const dq = {
      id: 5,
      day: 'd',
      area: 'x',
      area_label: 'X',
      language: 'en',
      text: 'Smell of childhood?',
      source: 'bank',
      entry_id: null,
      status: 'open',
    }
    const sent = mockApi({
      'GET /api/daily-question': { question: dq },
      'POST /api/daily-question/5/answer': { follow_up: 'You said “Bread”. Why did that matter to you?' },
    })
    render(
      <AppProvider>
        <DailyQuestion />
      </AppProvider>,
    )
    await screen.findByText(dq.text)
    fireEvent.change(screen.getByLabelText(dq.text), { target: { value: 'Bread.' } })
    fireEvent.click(screen.getByText('Save answer'))
    const fu = await screen.findByText(/Why did that matter/)
    fireEvent.change(screen.getByLabelText(fu.textContent!), { target: { value: 'My grandma baked.' } })
    fireEvent.click(screen.getByText('Save'))
    await waitFor(() => expect(sent).toContainEqual(['POST /api/daily-question/5/more', { text: 'My grandma baked.' }]))
  })
})
