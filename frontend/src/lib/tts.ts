// Spoken replies via the browser's built-in Web Speech API (Phase 1).
// onMouth gets 0..1 "mouth open" values so the avatar can move its mouth.
//
// Privacy: some browser voices (e.g. Chrome's "Google Deutsch") are NETWORK voices that
// send the text to a server. We only ever use voices with localService === true, and we
// always set the voice explicitly (the browser default could be a network voice).
// No local voice for the language → we don't speak; the reply stays text-only.
import { useEffect, useState } from 'react'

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
  if (ttsSupported()) window.speechSynthesis.cancel()
}

export function speak(text: string, lang: string, onMouth: (v: number) => void, onEnd: () => void): void {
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
      onMouth(0.25 + 0.35 * Math.abs(Math.sin(t * 0.9)))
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
