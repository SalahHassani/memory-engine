import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { EntryTags } from '../components/EntryTags'
import { QualityCards } from '../components/QualityCards'
import type { Tag } from '../lib/api'

function mockApi(routes: Record<string, unknown>, status: Record<string, number> = {}) {
  const sent: [string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url}`
      sent.push([key, typeof init?.body === 'string' ? JSON.parse(init.body) : null])
      return new Response(JSON.stringify(routes[key] ?? { ok: true }), { status: status[key] ?? 200 })
    }),
  )
  return sent
}

const wrap = (n: React.ReactNode) => render(<AppProvider>{n}</AppProvider>)

describe('Data quality', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('confirms a suggested tag and refuses a name as a person tag', async () => {
    const tags: Tag[] = [{ id: 7, kind: 'topic', value: 'work', status: 'suggested' }]
    const confirmed = [{ ...tags[0], status: 'confirmed' }]
    const sent = mockApi({ 'POST /api/tags/7/confirm': { tags: confirmed } }, { 'POST /api/entries/3/tags': 422 })
    const onChange = vi.fn()
    wrap(<EntryTags entryId={3} tags={tags} onChange={onChange} />)
    fireEvent.click(screen.getByLabelText('Keep tag work'))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(confirmed))
    fireEvent.click(screen.getByText('+ tag'))
    fireEvent.change(screen.getByLabelText('Tag type'), { target: { value: 'person' } })
    fireEvent.change(screen.getByLabelText('Tag'), { target: { value: 'Lena' } })
    fireEvent.click(screen.getByText('Add'))
    await screen.findByText('Use the role (like "sister"), not the name.')
    expect(sent).toContainEqual(['POST /api/entries/3/tags', { kind: 'person', value: 'Lena' }])
  })

  it('asks before marking private, merges duplicates with undo', async () => {
    const sent = mockApi({
      'GET /api/quality/sensitive': {
        items: [{ tag_id: 5, value: 'secret', entry_id: 2, created_at: '2026-12-01T10:00', text: 'PIN is 1234' }],
      },
      'GET /api/quality/duplicates': {
        pairs: [
          {
            a: { id: 10, created_at: '2026-12-01T10:00', kind: 'text', text: 'Night shifts drain me.' },
            b: { id: 11, created_at: '2026-12-01T10:05', kind: 'text', text: 'Night shifts drain me!' },
            similarity: 1,
          },
        ],
      },
      'POST /api/quality/duplicates/merge': { merge_id: 4 },
    })
    wrap(<QualityCards />)
    await screen.findByText(/keep secret/)
    fireEvent.click(screen.getByText('Yes, mark it'))
    await waitFor(() => expect(sent.map((x) => x[0])).toContain('POST /api/tags/5/confirm'))
    await screen.findByText('Night shifts drain me.')
    fireEvent.click(screen.getByText('Merge'))
    await waitFor(() =>
      expect(sent).toContainEqual(['POST /api/quality/duplicates/merge', { keep_id: 10, remove_id: 11 }]),
    )
    fireEvent.click(await screen.findByText('Undo'))
    await waitFor(() => expect(sent.map((x) => x[0])).toContain('POST /api/quality/merges/4/undo'))
  })
})
