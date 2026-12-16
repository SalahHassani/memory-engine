import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Home } from './Home'

type Call = [string, string, Record<string, unknown> | null]

function mockApi(handler: (url: string, method: string, body: Record<string, unknown> | null) => unknown) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      return new Response(JSON.stringify(handler(url, method, body) ?? {}), { status: 200 })
    }),
  )
  return calls
}

const draft = {
  conversation_id: 7,
  message_id: 42,
  mode: 'me_now',
  sounds_like_you: 72,
  reply: 'Dear Tom, thank you kindly for the invitation.',
  mood: 'neutral',
  used_memories: [],
  help: null,
}

describe('Phase 3 modes', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('shows four mode chips; key 2 switches to Me Now; later modes are not ready yet', async () => {
    const calls = mockApi((url) => (url === '/api/chat' ? draft : { initialized: true, unlocked: false }))
    render(
      <AppProvider>
        <Home />
      </AppProvider>,
    )
    const group = screen.getByRole('radiogroup', { name: 'Mode' })
    const chips = screen.getAllByRole('radio')
    expect(group).toBeInTheDocument()
    expect(chips.map((c) => c.textContent)).toEqual(['💬 Companion', '✍️ Me Now', '🌅 Future Me', '🔀 Two Futures'])
    expect(chips[2]).not.toBeDisabled()
    expect(chips[3]).toBeDisabled()
    expect(chips[0]).toHaveAttribute('aria-checked', 'true')

    fireEvent.keyDown(window, { key: '2' })
    expect(screen.getByRole('radio', { name: /Me Now/ })).toHaveAttribute('aria-checked', 'true')
    // typing a "1" in the input does not switch modes
    const input = screen.getByLabelText(/How would I reply/)
    fireEvent.keyDown(input, { key: '1' })
    expect(screen.getByRole('radio', { name: /Me Now/ })).toHaveAttribute('aria-checked', 'true')

    fireEvent.change(input, { target: { value: "How would I reply to Tom's invite?" } })
    fireEvent.submit(input.closest('form')!)
    expect(await screen.findByText('Sounds like you: 72%')).toBeInTheDocument()
    expect(calls.find(([, u]) => u === '/api/chat')?.[2]).toMatchObject({ mode: 'me_now' })
  })

  it('"Not like me" saves my own version; "Yes, that\'s me" just records it', async () => {
    localStorage.setItem('me.mode', 'me_now')
    const calls = mockApi((url) => {
      if (url === '/api/chat') return draft
      if (url === '/api/messages/42/feedback') return { message_id: 42, feedback: 'not_me', example_id: 9 }
      return { initialized: true, unlocked: false }
    })
    render(
      <AppProvider>
        <Home />
      </AppProvider>,
    )
    const input = screen.getByLabelText(/How would I reply/)
    fireEvent.change(input, { target: { value: "How would I reply to Tom's invite?" } })
    fireEvent.submit(input.closest('form')!)
    fireEvent.click(await screen.findByRole('button', { name: /Not like me/ }))
    const box = screen.getByLabelText('How would you really say it?')
    expect(box).toHaveValue(draft.reply)
    fireEvent.change(box, { target: { value: 'Hey Tom, count me in!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save my version' }))
    expect(await screen.findByText(/waiting in Dataset review/)).toBeInTheDocument()
    expect(calls).toContainEqual([
      'POST',
      '/api/messages/42/feedback',
      { verdict: 'not_me', fixed: 'Hey Tom, count me in!' },
    ])
  })

  it('"Yes, that\'s me" sends verdict me', async () => {
    localStorage.setItem('me.mode', 'me_now')
    const calls = mockApi((url) => {
      if (url === '/api/chat') return draft
      if (url.endsWith('/feedback')) return { message_id: 42, feedback: 'me', example_id: null }
      return { initialized: true, unlocked: false }
    })
    render(
      <AppProvider>
        <Home />
      </AppProvider>,
    )
    const input = screen.getByLabelText(/How would I reply/)
    fireEvent.change(input, { target: { value: 'What would I say?' } })
    fireEvent.submit(input.closest('form')!)
    fireEvent.click(await screen.findByRole('button', { name: /Yes, that’s me/ }))
    await waitFor(() =>
      expect(calls).toContainEqual(['POST', '/api/messages/42/feedback', { verdict: 'me', fixed: null }]),
    )
    expect(await screen.findByText('Thanks, noted.')).toBeInTheDocument()
  })

  it('Future Me: key 3, years slider, reflection label and future_years in the request', async () => {
    const calls = mockApi((url) => {
      if (url === '/api/chat')
        return { ...draft, mode: 'future_me', future_years: 10, sounds_like_you: null, reply: 'I remember that worry.' }
      if (url === '/api/settings') return { future_years: 15, voice_replies: false }
      return { initialized: true, unlocked: false }
    })
    render(
      <AppProvider>
        <Home />
      </AppProvider>,
    )
    fireEvent.keyDown(window, { key: '3' })
    expect(screen.getByText('Future Me is a reflection tool, not a prediction.')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /future self 10 years ahead/ })).toBeInTheDocument()
    const slider = screen.getByRole('slider')
    fireEvent.change(slider, { target: { value: '15' } })
    fireEvent.keyUp(slider, { key: 'ArrowRight' })
    await waitFor(() => expect(calls).toContainEqual(['PATCH', '/api/settings', { future_years: 15 }]))
    const input = screen.getByLabelText('Ask your future self…')
    fireEvent.change(input, { target: { value: 'Should I keep going with German?' } })
    fireEvent.submit(input.closest('form')!)
    expect((await screen.findAllByText('I remember that worry.')).length).toBeGreaterThan(0)
    expect(calls.find(([, u]) => u === '/api/chat')?.[2]).toMatchObject({ mode: 'future_me', future_years: 15 })
    expect(screen.queryByText(/Sounds like you/)).toBeNull()
  })
})
