import { afterEach, describe, expect, it, vi } from 'vitest'
import { pickLocalVoice, speak } from './tts'

type V = { name: string; lang: string; localService: boolean }
const google: V = { name: 'Google Deutsch', lang: 'de-DE', localService: false }
const espeak: V = { name: 'eSpeak German', lang: 'de-DE', localService: true }
const englishNet: V = { name: 'Google US English', lang: 'en-US', localService: false }

function mockSpeech(voices: V[]) {
  const spoken: { voice: V | null; text: string }[] = []
  class Utt {
    voice: V | null = null
    lang = ''
    rate = 1
    onstart: (() => void) | null = null
    onend: (() => void) | null = null
    onerror: (() => void) | null = null
    onboundary: (() => void) | null = null
    text: string
    constructor(text: string) {
      this.text = text
    }
  }
  vi.stubGlobal('SpeechSynthesisUtterance', Utt)
  Object.defineProperty(window, 'speechSynthesis', {
    configurable: true,
    value: {
      getVoices: () => voices,
      cancel: vi.fn(),
      speak: (u: Utt) => spoken.push({ voice: u.voice, text: u.text }),
    },
  })
  return spoken
}

describe('text to speech never uses a network voice', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    // @ts-expect-error test cleanup
    delete window.speechSynthesis
  })

  it('picks only voices with localService === true', () => {
    expect(pickLocalVoice([google, espeak], 'de')).toBe(espeak)
    expect(pickLocalVoice([google, englishNet], 'de')).toBeUndefined()
    expect(pickLocalVoice([englishNet], 'en')).toBeUndefined()
  })

  it('speaks with the local voice even when a network voice comes first', () => {
    const spoken = mockSpeech([google, espeak])
    const onEnd = vi.fn()
    speak('Hallo', 'de', () => {}, onEnd, 'browser')
    expect(spoken).toHaveLength(1)
    expect(spoken[0].voice).toBe(espeak)
  })

  it('does not speak at all when only network voices exist', () => {
    const spoken = mockSpeech([google, englishNet])
    const onEnd = vi.fn()
    speak('private reply', 'de', () => {}, onEnd, 'browser')
    speak('private reply', 'en', () => {}, onEnd, 'browser')
    expect(spoken).toHaveLength(0)
    expect(onEnd).toHaveBeenCalledTimes(2)
  })
})

describe('Piper voice and lip sync (Phase 3 step 7)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('picks mouth shapes from loudness and frequency bands', async () => {
    const { visemeFor } = await import('./tts')
    expect(visemeFor(0.01, 0.5, 0.5)).toBe('closed')
    expect(visemeFor(0.4, 0.3, 0.4)).toBe('wide')
    expect(visemeFor(0.3, 0.6, 0.1)).toBe('round')
    expect(visemeFor(0.7, 0.6, 0.2)).toBe('open')
  })

  it('plays Piper audio from our own backend, not a browser voice', async () => {
    const urls: string[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        urls.push(url)
        return new Response('RIFF', { status: 200, headers: { 'Content-Type': 'audio/wav' } })
      }),
    )
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:local', revokeObjectURL: () => {} }))
    const played: string[] = []
    class FakeAudio {
      src: string
      onended: ((e: Event) => void) | null = null
      onerror: (() => void) | null = null
      constructor(src: string) {
        this.src = src
      }
      async play() {
        played.push(this.src)
        setTimeout(() => this.onended?.(new Event('ended')), 0)
      }
      pause() {}
    }
    vi.stubGlobal('Audio', FakeAudio)
    const synth = mockSpeech([espeak])
    const ended = await new Promise<boolean>((resolve) =>
      speak(
        'Hallo',
        'de',
        () => {},
        () => resolve(true),
        'piper',
      ),
    )
    expect(ended).toBe(true)
    expect(urls).toEqual(['/api/tts'])
    expect(played).toEqual(['blob:local'])
    expect(synth).toHaveLength(0)
  })

  it('falls back to a LOCAL browser voice only when Piper is not installed', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('{"detail":"no voice"}', { status: 503 })),
    )
    vi.stubGlobal('Audio', class {})
    const synth = mockSpeech([google, espeak])
    speak(
      'Hallo',
      'de',
      () => {},
      () => {},
      'piper',
    )
    await vi.waitFor(() => expect(synth).toHaveLength(1))
    expect(synth[0].voice?.localService).toBe(true)
  })
})
