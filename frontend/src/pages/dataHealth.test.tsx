import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { DataHealth, type Health } from './DataHealth'

const zero = { journal: 0, voice: 0, photo: 0, life_story: 0, opinions: 0, practice: 0, imports: 0, chat: 0 }
const weeks = Array.from({ length: 12 }, (_, i) => ({
  week: `2026-${String(9 + Math.floor(i / 4)).padStart(2, '0')}-0${(i % 4) + 1}`,
  by_source: { ...zero, journal: i, voice: i % 3 },
  total: i + (i % 3),
}))
const health: Health = {
  totals: { entries: 120, voice_minutes: 42.5, photos: 7, approved: 150, own_words_ratio: 0.4, own_words_target: 0.6 },
  weekly: weeks,
  coverage: {
    target_per_area: 71,
    weakest: ['work'],
    areas: [
      { area: 'work', label: 'Work', approved: 2, pending: 0, level: 0.03, weak: true },
      { area: 'family', label: 'Family', approved: 40, pending: 1, level: 0.56, weak: false },
    ],
  },
  people: { total: 3, roles: { sister: 1, friend: 2 }, untold: 2 },
  languages: { en: 120, de: 30 },
  meter: { approved: 150, trial: 300, recommended: 1000, per_week: 10, weeks_to_trial: 15, weeks_to_recommended: 85 },
  suggestions: [
    { kind: 'own_words', ratio: 0.4 },
    { kind: 'practice', area: 'work', label: 'Work' },
  ],
}

describe('Data Health', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    window.location.hash = ''
  })

  it('shows totals, honest pace and starts a weak-area practice in one tap', async () => {
    const sent: string[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        sent.push(`${init?.method ?? 'GET'} ${url} ${init?.body ?? ''}`)
        return new Response(JSON.stringify(url === '/api/data-health' ? health : { added: 3, items: [] }))
      }),
    )
    render(
      <AppProvider>
        <DataHealth />
      </AppProvider>,
    )
    await screen.findByText('42.5')
    expect(screen.getByText('40%')).toBeTruthy()
    expect(screen.getByText(/about 15 weeks to a trial, about 85 weeks/)).toBeTruthy()
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('150')
    expect(screen.getByLabelText('Journal: 66 in the last 12 weeks')).toBeTruthy()
    expect(screen.getByText('weak area')).toBeTruthy()
    fireEvent.click(screen.getByText('Show as table'))
    expect(screen.getByRole('table')).toBeTruthy()
    fireEvent.click(screen.getByText('Start practice'))
    await waitFor(() => expect(window.location.hash).toBe('#/practice'))
    expect(sent).toContain('POST /api/practice/focus {"area":"work"}')
  })
})
