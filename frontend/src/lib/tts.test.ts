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
    speak('Hallo', 'de', () => {}, onEnd)
    expect(spoken).toHaveLength(1)
    expect(spoken[0].voice).toBe(espeak)
  })

  it('does not speak at all when only network voices exist', () => {
    const spoken = mockSpeech([google, englishNet])
    const onEnd = vi.fn()
    speak('private reply', 'de', () => {}, onEnd)
    speak('private reply', 'en', () => {}, onEnd)
    expect(spoken).toHaveLength(0)
    expect(onEnd).toHaveBeenCalledTimes(2)
  })
})
