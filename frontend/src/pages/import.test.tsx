import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { Preview } from '../lib/imports'
import { ImportPage } from './Import'

const preview = (owner: string, kept: number): Preview => ({
  token: 'tok',
  source: 'whatsapp',
  kind: 'chat',
  messages: 10,
  date_from: '2024-03-14',
  date_to: '2024-03-16',
  files: { read: 1, skipped: 0 },
  owner,
  senders: [
    { key: 'Alex Beispiel', name: 'Alex Beispiel', count: 4, me: owner === 'Alex Beispiel' },
    { key: 'Lena Beispiel', name: 'Lena Beispiel', count: 6, me: owner === 'Lena Beispiel' },
  ],
  people: ['my sister'],
  counts: { mine: 4, context: 2, too_short: 1 },
  kept,
  sample: [{ context: 'Kommst du Sonntag zu Mama?', text: 'Sonntag klappt, ich bringe den Apfelkuchen mit.' }],
})

function mockApi() {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body
      calls.push([method, url, typeof body === 'string' ? JSON.parse(body) : body instanceof FormData ? 'form' : null])
      let res: unknown = { initialized: true, unlocked: false }
      if (url === '/api/import/jobs') res = []
      else if (url === '/api/import/preview') res = preview('Alex Beispiel', 2)
      else if (url.startsWith('/api/import/preview/tok?owner=')) res = preview('Lena Beispiel', 3)
      else if (url === '/api/import/preview/tok/start') res = { id: 1 }
      return new Response(JSON.stringify(res), { status: 200 })
    }),
  )
  return calls
}

describe('import', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a preview, lets me pick myself, and starts the import', async () => {
    const calls = mockApi()
    const { container } = render(
      <AppProvider>
        <ImportPage />
      </AppProvider>,
    )
    const input = container.querySelector('input[type=file]') as HTMLInputElement
    const file = new File(['14.03.24, 09:12 - Alex Beispiel: hi'], 'chat.txt', { type: 'text/plain' })
    fireEvent.change(input, { target: { files: [file] } })
    expect(await screen.findByText('2024-03-14 – 2024-03-16')).toBeInTheDocument()
    expect(screen.getByText('my sister')).toBeInTheDocument()
    expect(screen.getByText(/Messages from others used as the question/)).toBeInTheDocument()
    expect(screen.getByText(/Kommst du Sonntag/)).toBeInTheDocument()

    fireEvent.click(screen.getByLabelText(/Lena Beispiel/))
    expect(await screen.findByRole('button', { name: 'Import 3 entries' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Keep original in vault/))
    fireEvent.click(screen.getByRole('button', { name: 'Import 3 entries' }))
    await waitFor(() => expect(calls.some(([, u]) => u === '/api/import/preview/tok/start')).toBe(true))
    const startCall = calls.find(([, u]) => u === '/api/import/preview/tok/start')!
    expect(startCall[2]).toEqual({ owner: 'Lena Beispiel', keep_original: true })
    expect(calls.find(([, u]) => u === '/api/import/preview')![2]).toBe('form')
  })
})
