import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { LifeStory } from './LifeStory'
import type { Chapter } from '../lib/collect'

const base: Chapter = {
  key: 'childhood',
  title: 'Childhood',
  area: 'childhood',
  total: 6,
  answered: 0,
  handled: 0,
  progress: 0,
  status: 'not_started',
  next_index: 0,
  next_question: 'Where did you grow up?',
  summary: null,
  summary_draft: null,
  answers: [],
}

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

describe('Life Story', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows chapter progress and answers the next question', async () => {
    const after: Chapter = {
      ...base,
      progress: 14,
      status: 'in_progress',
      answered: 1,
      handled: 1,
      next_index: 1,
      next_question: 'What is your earliest memory?',
      answers: [
        {
          id: 1,
          question_index: 0,
          question: 'Where did you grow up?',
          answer: 'Leipzig',
          status: 'answered',
          sensitivity: 'normal',
        },
      ],
    }
    const sent = mockApi({
      'GET /api/life-story': { chapters: [{ ...base, progress: 60, status: 'in_progress' }] },
      'GET /api/life-story/childhood': base,
      'POST /api/life-story/childhood/answer': after,
    })
    render(
      <AppProvider>
        <LifeStory />
      </AppProvider>,
    )
    expect(await screen.findByRole('progressbar', { name: 'Childhood: 60%' })).toBeTruthy()
    fireEvent.click(screen.getByText('Childhood'))
    await screen.findByText('Where did you grow up?')
    fireEvent.change(screen.getByLabelText('Where did you grow up?'), { target: { value: 'Leipzig' } })
    fireEvent.change(screen.getByLabelText('Privacy'), { target: { value: 'private' } })
    fireEvent.click(screen.getByText('Save and next'))
    await screen.findByText('What is your earliest memory?')
    expect(sent).toContainEqual([
      'POST /api/life-story/childhood/answer',
      { index: 0, text: 'Leipzig', skip: false, sensitivity: 'private' },
    ])
  })

  it('drafts and saves the chapter summary', async () => {
    const ready: Chapter = { ...base, status: 'summary', next_index: null, next_question: null, progress: 86 }
    const done: Chapter = { ...ready, status: 'done', progress: 100, summary: 'My childhood was loud and happy.' }
    const sent = mockApi({
      'GET /api/life-story': { chapters: [ready] },
      'GET /api/life-story/childhood': ready,
      'POST /api/life-story/childhood/draft': { draft: 'My childhood was loud.' },
      'POST /api/life-story/childhood/summary': done,
    })
    render(
      <AppProvider>
        <LifeStory />
      </AppProvider>,
    )
    fireEvent.click(await screen.findByText('Childhood'))
    fireEvent.click(await screen.findByText(/Draft from my answers/))
    const box = screen.getByLabelText('Chapter summary') as HTMLTextAreaElement
    await screen.findByDisplayValue('My childhood was loud.')
    fireEvent.change(box, { target: { value: 'My childhood was loud and happy.' } })
    fireEvent.click(screen.getByText('Save summary'))
    await screen.findByText('Your summary')
    expect(sent).toContainEqual([
      'POST /api/life-story/childhood/summary',
      { text: 'My childhood was loud and happy.' },
    ])
  })
})
