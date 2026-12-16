import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { LinkSource, PhotoEntry } from '../components/PhotoEntry'
import { LinkForm } from '../components/LinkForm'
import { CalendarImport } from '../components/CalendarImport'
import type { Entry } from '../lib/api'

const base: Entry = {
  id: 7,
  created_at: '2026-12-16T10:00:00Z',
  kind: 'photo',
  text: 'Sunday',
  mood: null,
  media_id: 'm1',
  status: 'new',
  sensitivity: 'normal',
}

function mockApi(routes: Record<string, unknown>) {
  const sent: [string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push([key, typeof init?.body === 'string' ? JSON.parse(init.body) : null])
      if (url.startsWith('/api/vault/')) return new Response(new Blob([new Uint8Array([1])]))
      return new Response(JSON.stringify(routes[key] ?? { unlocked: false }))
    }),
  )
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} }))
  return sent
}

describe('Photo journaling', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows the question and sends my answer', async () => {
    const answered = { ...base, text: 'Sunday\n\nMy sister', meta: { described: true, answered: true } }
    const sent = mockApi({ 'POST /api/entries/7/answer': answered })
    const onChange = vi.fn()
    render(
      <AppProvider>
        <PhotoEntry
          entry={{ ...base, meta: { described: true, description: 'Two people at a lake.', question: 'Who is this?' } }}
          onChange={onChange}
        />
      </AppProvider>,
    )
    expect(screen.getByText(/Two people at a lake/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Who is this?'), { target: { value: 'My sister' } })
    fireEvent.click(screen.getByText('Answer'))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(answered))
    expect(sent).toContainEqual(['POST /api/entries/7/answer', { text: 'My sister' }])
  })

  it('shows a link as text only and saves a quote with my thought', async () => {
    const sent = mockApi({ 'POST /api/entries/link': { ...base, kind: 'link' } })
    render(
      <AppProvider>
        <LinkSource entry={{ ...base, kind: 'link', meta: { url: 'https://example.org/x', quote: 'Less is more' } }} />
        <LinkForm onSaved={vi.fn()} onCancel={vi.fn()} />
      </AppProvider>,
    )
    expect(screen.queryByRole('link')).toBeNull() // never a clickable or fetched link
    expect(screen.getByText('https://example.org/x')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Quote (optional)'), { target: { value: 'Less is more' } })
    fireEvent.change(screen.getByLabelText('What do you think about it?'), { target: { value: 'Mostly true.' } })
    fireEvent.click(screen.getByText('Save'))
    await waitFor(() =>
      expect(sent).toContainEqual([
        'POST /api/entries/link',
        { url: '', quote: 'Less is more', thought: 'Mostly true.' },
      ]),
    )
  })
})

describe('Calendar import', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('uploads an .ics file and reports what was added', async () => {
    mockApi({
      'GET /api/calendar/stats': { events: 0, first: null, last: null },
      'POST /api/calendar/import': { added: 3, future_skipped: 1, duplicates: 0, found: 4 },
    })
    render(
      <AppProvider>
        <CalendarImport />
      </AppProvider>,
    )
    const input = screen.getByLabelText('Choose .ics file')
    fireEvent.change(input, { target: { files: [new File(['BEGIN:VCALENDAR'], 'my.ics', { type: 'text/calendar' })] } })
    await screen.findByText('3 events added, 1 future events skipped, 0 already there.')
  })
})
