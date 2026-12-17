import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { CaptureNote } from '../components/CaptureNote'
import { PhoneSync } from '../components/PhoneSync'

function mockApi(status: Record<string, number>) {
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? 'GET'} ${url}`)
      const body = url === '/api/capture/status' ? status : url === '/api/auth/status' ? { unlocked: false } : {}
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  return calls
}

describe('Captures processed note', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('says how many captures were processed and marks them seen on dismiss', async () => {
    const calls = mockApi({ processed_unseen: 3, files: 0, waiting: 0, failed: 0 })
    render(
      <AppProvider>
        <CaptureNote />
      </AppProvider>,
    )
    await screen.findByText('3 new captures processed.')
    fireEvent.click(screen.getByLabelText('Dismiss'))
    await waitFor(() => expect(calls).toContain('POST /api/capture/seen'))
    expect(screen.queryByText('3 new captures processed.')).toBeNull()
  })

  it('shows nothing when there is nothing new', async () => {
    const calls = mockApi({ processed_unseen: 0, files: 0, waiting: 0, failed: 0 })
    const { container } = render(
      <AppProvider>
        <CaptureNote />
      </AppProvider>,
    )
    await waitFor(() => expect(calls).toContain('GET /api/capture/status'))
    expect(container.textContent).toBe('')
  })
})

describe('Phone sync guide', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows the folder to share, the steps and a warning for old files', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        const body =
          url === '/api/capture/phone'
            ? { path: '/home/a/.memory-engine/inbox/phone', exists: true, syncthing: false, waiting: 1, old_files: 1 }
            : { unlocked: false }
        return new Response(JSON.stringify(body))
      }),
    )
    render(
      <AppProvider>
        <PhoneSync />
      </AppProvider>,
    )
    await screen.findByText('/home/a/.memory-engine/inbox/phone')
    expect(screen.getByRole('alert').textContent).toContain('more than 24 hours')
    expect(screen.getByText(/Möbius Sync/)).toBeTruthy()
    expect(screen.getByText(/not encrypted by Memory Engine/)).toBeTruthy()
  })
})
