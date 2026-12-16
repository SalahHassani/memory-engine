// Spoken replies via the browser's built-in Web Speech API (Phase 1).
// onMouth gets 0..1 "mouth open" values so the avatar can move its mouth.
//
// Privacy: some browser voices (e.g. Chrome's "Google Deutsch") are NETWORK voices that
// send the text to a server. We only ever use voices with localService === true, and we
// always set the voice explicitly (the browser default could be a network voice).
// No local voice for the language → we don't speak; the reply stays text-only.
import { useEffect, useState } from 'react'
import { api } from './api'

// Phase 3: the main voice is Piper, running locally in the backend (POST /api/tts returns
// a WAV from our own origin). The avatar's mouth follows the real audio through a Web
// Audio analyser. Browser voices stay only as a fallback, and only local ones.
export type Viseme = 'closed' | 'open' | 'wide' | 'round'
export type MouthFn = (open: number, viseme?: Viseme) => void
export type TtsEngine = 'piper' | 'browser'

/** Mouth shape from loudness (0..1) and the energy in low (<1 kHz) vs high (2-5 kHz) bands. */
export function visemeFor(level: number, low: number, high: number): Viseme {
  if (level < 0.04) return 'closed'
  if (high > low * 0.6) return 'wide' // "ee", "s": bright sounds, lips spread
  if (low > high * 3 && level < 0.5) return 'round' // "oo", "o": dark sounds, lips rounded
  return 'open'
}

let audio: HTMLAudioElement | null = null
let audioCtx: AudioContext | null = null
let raf = 0

async function speakPiper(text: string, lang: string, onMouth: MouthFn, onEnd: () => void): Promise<void> {
  const blob = await api.blob('/api/tts', 'POST', { text, lang: lang.slice(0, 2) })
  const url = URL.createObjectURL(blob)
  const a = new Audio(url)
  audio = a
  const done = () => {
    cancelAnimationFrame(raf)
    URL.revokeObjectURL(url)
    if (audio === a) audio = null
    onMouth(0, 'closed')
    onEnd()
  }
  a.onended = done
  a.onerror = done
  try {
    audioCtx ??= new AudioContext()
    const an = audioCtx.createAnalyser()
    an.fftSize = 1024
    audioCtx.createMediaElementSource(a).connect(an)
    an.connect(audioCtx.destination)
    const time = new Uint8Array(an.fftSize)
    const freq = new Uint8Array(an.frequencyBinCount)
    const hz = audioCtx.sampleRate / an.fftSize
    const band = (from: number, to: number) => {
      let sum = 0
      const [i, j] = [Math.floor(from / hz), Math.ceil(to / hz)]
      for (let k = i; k < j; k++) sum += freq[k]
      return sum / Math.max(1, j - i) / 255
    }
    const tick = () => {
      an.getByteTimeDomainData(time)
      an.getByteFrequencyData(freq)
      let sq = 0
      for (const v of time) sq += ((v - 128) / 128) ** 2
      const level = Math.min(1, Math.sqrt(sq / time.length) * 3)
      onMouth(level, visemeFor(level, band(80, 1000), band(2000, 5000)))
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
  } catch {
    /* no Web Audio: the audio still plays, the mouth just stays calm */
  }
  await a.play()
}

export function ttsSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

type VoiceLike = Pick<SpeechSynthesisVoice, 'lang' | 'localService'>

/** The first voice for `lang` that runs on this computer, or undefined. */
export function pickLocalVoice<V extends VoiceLike>(voices: readonly V[], lang: string): V | undefined {
  return voices.find((v) => v.localService === true && v.lang.toLowerCase().startsWith(lang.toLowerCase()))
}

export function localVoiceFor(lang: string): SpeechSynthesisVoice | undefined {
  if (!ttsSupported()) return undefined
  return pickLocalVoice(window.speechSynthesis.getVoices(), lang)
}

/** Whether a local voice exists for `lang`; updates when the browser finishes loading voices. */
export function useHasLocalVoice(lang: string): boolean {
  const [has, setHas] = useState(() => !!localVoiceFor(lang))
  useEffect(() => {
    if (!ttsSupported()) return
    const update = () => setHas(!!localVoiceFor(lang))
    update()
    window.speechSynthesis.addEventListener?.('voiceschanged', update)
    return () => window.speechSynthesis.removeEventListener?.('voiceschanged', update)
  }, [lang])
  return has
}

export function stopSpeaking() {
  if (audio) {
    audio.pause()
    audio.onended?.(new Event('ended'))
  }
  if (ttsSupported()) window.speechSynthesis.cancel()
}

/** Speak a reply: Piper first (local), else a LOCAL browser voice, else text only. */
export function speak(text: string, lang: string, onMouth: MouthFn, onEnd: () => void, engine: TtsEngine = 'piper') {
  if (engine === 'piper' && text.trim() && typeof Audio !== 'undefined') {
    stopSpeaking()
    speakPiper(text, lang, onMouth, onEnd).catch(() => speakBrowser(text, lang, onMouth, onEnd))
    return
  }
  speakBrowser(text, lang, onMouth, onEnd)
}

function speakBrowser(text: string, lang: string, onMouth: MouthFn, onEnd: () => void): void {
  const voice = localVoiceFor(lang)
  if (!voice || !text.trim()) return onEnd() // no local voice: text only, nothing leaves the computer
  stopSpeaking()
  const u = new SpeechSynthesisUtterance(text)
  u.lang = voice.lang
  u.voice = voice
  u.rate = 1.0
  let timer: number | undefined
  let t = 0
  u.onstart = () => {
    // Gentle mouth movement while speaking; word boundaries add an extra pop.
    timer = window.setInterval(() => {
      t += 1
      onMouth(0.25 + 0.35 * Math.abs(Math.sin(t * 0.9)), 'open')
    }, 90)
  }
  u.onboundary = () => onMouth(0.85)
  const done = () => {
    window.clearInterval(timer)
    onMouth(0)
    onEnd()
  }
  u.onend = done
  u.onerror = done
  window.speechSynthesis.speak(u)
}
