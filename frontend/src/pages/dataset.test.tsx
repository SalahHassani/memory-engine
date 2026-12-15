import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { Example } from '../lib/dataset'
import { Review } from './Dataset'

const ex = (id: number, a: string, extra: Partial<Example> = {}): Example => ({
  id,
  uid: `ex_${id}`,
  created_at: '2026-12-15T10:00:00+00:00',
  messages: [
    { role: 'system', content: 'You are Alex Beispiel. Speak as yourself.' },
    { role: 'user', content: `Question ${id}?` },
    { role: 'assistant', content: a },
  ],
  type: 'opinion',
  topic: 'work',
  language: 'en',
  generator: 'local',
  quality: 0.9,
  quality_detail: { problems: [] },
  status: 'pending',
  reject_reason: null,
  edited: false,
  split: 'train',
  source_entry_id: 7,
  source_kind: 'entry',
  source: { id: 7, created_at: '2026-12-15T09:00:00+00:00', kind: 'text', text: 'The original entry text.' },
  ...extra,
})

function mockApi(examples: Example[]) {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push([method, url, init?.body ? JSON.parse(String(init.body)) : null])
      let body: unknown = { initialized: true, unlocked: false }
      if (url.startsWith('/api/dataset/examples?')) body = { total: examples.length, examples }
      else if (url.startsWith('/api/dataset/examples/')) body = { ...examples[0], status: 'pending' }
      else if (url.startsWith('/api/dataset/batch-approve')) body = { approved: [1, 2], skipped_secret: [] }
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  return calls
}

const renderReview = (onChange = () => {}) =>
  render(
    <AppProvider>
      <Review onChange={onChange} />
    </AppProvider>,
  )

describe('dataset review', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('approves with → and rejects with ←, one card at a time', async () => {
    const calls = mockApi([ex(1, 'First answer.'), ex(2, 'Second answer.'), ex(3, 'Third answer.')])
    const onChange = vi.fn()
    renderReview(onChange)
    expect(await screen.findByText('First answer.')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    expect(await screen.findByText('Second answer.')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    expect(await screen.findByText('Third answer.')).toBeInTheDocument()
    const posts = calls.filter(([m]) => m === 'POST').map(([, u]) => u)
    expect(posts).toEqual(['/api/dataset/examples/1/approve', '/api/dataset/examples/2/reject'])
    expect(onChange).toHaveBeenCalledTimes(2)
  })

  it('skips with S, edits with E and saves as an approved edit', async () => {
    const calls = mockApi([ex(1, 'First answer.'), ex(2, 'Second answer.')])
    renderReview()
    await screen.findByText('First answer.')
    fireEvent.keyDown(window, { key: 's' })
    expect(await screen.findByText('Second answer.')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'e' })
    const box = await screen.findByLabelText('Answer')
    fireEvent.change(box, { target: { value: 'Second answer, fixed.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save and approve' }))
    await waitFor(() => expect(calls.some(([m]) => m === 'PATCH')).toBe(true))
    const patch = calls.find(([m]) => m === 'PATCH')!
    expect(patch[1]).toBe('/api/dataset/examples/2')
    expect(patch[2]).toEqual({ question: 'Question 2?', answer: 'Second answer, fixed.', approve: true })
  })

  it('shows the source entry on tap and offers batch approve for the same entry', async () => {
    const calls = mockApi([ex(1, 'First answer.'), ex(2, 'Second answer.', { quality: 0.88 })])
    renderReview()
    fireEvent.click(await screen.findByRole('button', { name: /Source entry/ }))
    expect(screen.getByText('The original entry text.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Approve all 2 from this entry/ }))
    await waitFor(() => expect(calls.some(([, u]) => u === '/api/dataset/batch-approve')).toBe(true))
    expect(await screen.findByText(/Nothing to review/)).toBeInTheDocument()
  })
})
