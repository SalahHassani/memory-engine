import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Capture } from './Capture'

type Sent = { url: string; body: unknown }

function mockApi(reply: (url: string) => Response) {
  const sent: Sent[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/auth/status') return new Response(JSON.stringify({ initialized: true, unlocked: false }))
      const b = init?.body
      sent.push({ url, body: typeof b === 'string' ? JSON.parse(b) : b })
      return reply(url)
    }),
  )
  return sent
}

const ok = (locked: boolean) => () => new Response(JSON.stringify({ ok: true, id: 'x', locked }))

function renderCapture(close = vi.fn()) {
  render(
    <AppProvider>
      <Capture close={close} />
    </AppProvider>,
  )
  return close
}

describe('Quick capture window', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('Enter saves the note to the inbox and closes the window', async () => {
    const sent = mockApi(ok(false))
    const close = renderCapture()
    const box = screen.getByPlaceholderText("What's on your mind?")
    fireEvent.change(box, { target: { value: 'Buy a new bike bell' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    await screen.findByText('Got it.')
    expect(sent).toEqual([{ url: '/api/capture', body: { text: 'Buy a new bike bell', source: 'hotkey' } }])
    await waitFor(() => expect(close).toHaveBeenCalled(), { timeout: 2000 })
  })

  it('Shift+Enter does not save, and an empty note is never sent', () => {
    const sent = mockApi(ok(false))
    renderCapture()
    const box = screen.getByPlaceholderText("What's on your mind?")
    fireEvent.keyDown(box, { key: 'Enter' })
    fireEvent.change(box, { target: { value: 'line one' } })
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true })
    expect(sent).toEqual([])
  })

  it('says when the app is locked', async () => {
    mockApi(ok(true))
    renderCapture()
    const box = screen.getByPlaceholderText("What's on your mind?")
    fireEvent.change(box, { target: { value: 'while locked' } })
    fireEvent.click(screen.getByText('Save'))
    await screen.findByText("Got it. It's processed after you unlock.")
  })

  it('sends an attached photo with its caption', async () => {
    const sent = mockApi(ok(false))
    renderCapture()
    const file = new File([new Uint8Array([255, 216, 255])], 'IMG_2041.jpg', { type: 'image/jpeg' })
    fireEvent.change(screen.getByLabelText('Photo'), { target: { files: [file] } })
    fireEvent.change(screen.getByPlaceholderText("What's on your mind?"), { target: { value: 'sunset' } })
    fireEvent.click(screen.getByText('Save'))
    await screen.findByText('Got it.')
    const fd = sent[0].body as FormData
    expect(fd.get('kind')).toBe('photo')
    expect(fd.get('text')).toBe('sunset')
    expect((fd.get('file') as File).name).toBe('photo') // the real file name never leaves the window
  })

  it('explains a rate limit in plain words', async () => {
    mockApi(() => new Response(JSON.stringify({ detail: 'x' }), { status: 429 }))
    renderCapture()
    fireEvent.change(screen.getByPlaceholderText("What's on your mind?"), { target: { value: 'x' } })
    fireEvent.click(screen.getByText('Save'))
    await screen.findByText('Too many captures in a short time. Wait a minute.')
  })

  it('Escape closes', () => {
    mockApi(ok(false))
    const close = renderCapture()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(close).toHaveBeenCalled()
  })
})
