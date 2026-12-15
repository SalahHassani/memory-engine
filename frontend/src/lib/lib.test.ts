import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, setCsrf } from './api'
import { allKeys, germanKeys, translate } from './i18n'

describe('i18n', () => {
  it('has a German string for every UI key', () => {
    const missing = allKeys.filter((k) => k !== 'appName' && !germanKeys.includes(k))
    expect(missing).toEqual([])
  })
  it('interpolates variables and falls back to English', () => {
    expect(translate('de', 'growth.learned', { n: 4 })).toContain('4')
    expect(translate('de', 'appName')).toBe('Memory Engine')
  })
})

describe('api client', () => {
  afterEach(() => vi.restoreAllMocks())

  it('sends the CSRF token on changes but not on reads', async () => {
    const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    setCsrf('tok123')
    await api.get('/api/entries')
    await api.post('/api/entries', { text: 'hi' })
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][]
    expect((calls[0][1].headers as Record<string, string>)['X-CSRF-Token']).toBeUndefined()
    expect((calls[1][1].headers as Record<string, string>)['X-CSRF-Token']).toBe('tok123')
    expect(calls[1][1].credentials).toBe('same-origin')
  })

  it('raises ApiError with the server detail', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: 'cap reached' }), { status: 402 })),
    )
    await expect(api.post('/api/chat', { message: 'x' })).rejects.toEqual(new ApiError(402, 'cap reached'))
  })
})
