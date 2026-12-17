import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { GuardAlerts } from './GuardAlerts'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('puts a risky download in quarantine and can restore it', async () => {
  let quarantined = false
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? 'GET'} ${url}`)
      if (url.endsWith('/quarantine')) quarantined = true
      const ev = {
        id: 7,
        detected_at: '2026-12-17T10:00:00',
        severity: 'warning',
        check_name: 'download',
        title: 'x',
        detail: '2 items: a.pdf.exe; b.pdf.exe',
        path: null,
        status: 'new',
        items: [],
        quarantine: quarantined ? [{ id: 3, original_path: '/home/alex/Downloads/a.pdf.exe', restored_at: null }] : [],
      }
      const out = url.includes('/quarantine') ? { moved: 2 } : { events: [ev] }
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  render(
    <AppProvider>
      <GuardAlerts mode="home" />
    </AppProvider>,
  )
  fireEvent.click(await screen.findByRole('button', { name: /^quarantine/i }))
  expect(await screen.findByRole('status')).toHaveTextContent('2 file(s) moved to quarantine.')
  expect(await screen.findByText('In quarantine: a.pdf.exe')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^quarantine/i })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
  await waitFor(() => expect(calls).toContain('POST /api/guard/quarantine/3/restore'))
})
