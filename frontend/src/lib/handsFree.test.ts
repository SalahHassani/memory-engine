import { cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { STOP_WORDS, useHandsFree, type Partial } from './handsFree'

function fakeRecorder() {
  const r = {
    started: 0,
    stopped: 0,
    start: vi.fn(async () => {
      r.started++
    }),
    stop: vi.fn(async () => {
      r.stopped++
      return new Blob(['final'.repeat(1000)])
    }),
    snapshot: () => new Blob(['x'.repeat(3000)]),
  }
  return r
}

const opts = (over: object = {}) => ({
  enabled: true,
  phase: 'listen' as const,
  onLive: vi.fn(),
  onUtterance: vi.fn(),
  onStopWord: vi.fn(),
  onTimeout: vi.fn(),
  ...over,
})

describe('hands-free mode', () => {
  afterEach(cleanup)

  it('shows live captions and sends the utterance once the VAD says speech ended', async () => {
    const rec = fakeRecorder()
    const answers: Partial[] = [
      { text: 'Today I', speech: true, ended: false, vad: true },
      { text: 'Today I went jogging', speech: true, ended: true, vad: true },
    ]
    const post = vi.fn(async () => answers.shift()!)
    const o = opts()
    renderHook(() => useHandsFree(o, { makeRecorder: () => rec, post, intervalMs: 5 }))
    await waitFor(() => expect(o.onUtterance).toHaveBeenCalledTimes(1))
    expect(o.onLive).toHaveBeenNthCalledWith(1, 'Today I')
    expect(o.onLive).toHaveBeenLastCalledWith('Today I went jogging')
    expect(rec.stopped).toBe(1)
  })

  it('"stop" or "halt" while the twin speaks interrupts it, and the audio is discarded', async () => {
    const rec = fakeRecorder()
    const post = vi.fn(async () => ({ text: 'Halt, bitte', speech: true, ended: false, vad: true }))
    const o = opts({ phase: 'barge' })
    const { unmount } = renderHook(() => useHandsFree(o, { makeRecorder: () => rec, post, intervalMs: 5 }))
    await waitFor(() => expect(o.onStopWord).toHaveBeenCalled())
    unmount()
    expect(o.onUtterance).not.toHaveBeenCalled()
    expect(STOP_WORDS.test('Stopp!') && STOP_WORDS.test('stop') && !STOP_WORDS.test('stoplight')).toBe(true)
  })

  it('turns itself off after the silence timeout', async () => {
    let t = 0
    const post = vi.fn(async () => ({ text: '', speech: false, ended: false, vad: true }))
    const o = opts()
    renderHook(() =>
      useHandsFree(o, {
        makeRecorder: fakeRecorder,
        post,
        intervalMs: 5,
        silenceTimeoutMs: 60_000,
        now: () => (t += 20_000),
      }),
    )
    await waitFor(() => expect(o.onTimeout).toHaveBeenCalled())
  })

  it('does nothing when off', async () => {
    const rec = fakeRecorder()
    renderHook(() => useHandsFree(opts({ enabled: false }), { makeRecorder: () => rec }))
    await new Promise((r) => setTimeout(r, 20))
    expect(rec.started).toBe(0)
  })
})
