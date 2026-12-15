// Spoken replies via the browser's built-in Web Speech API (Phase 1).
// onMouth gets 0..1 "mouth open" values so the avatar can move its mouth.
export function ttsSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

export function stopSpeaking() {
  if (ttsSupported()) window.speechSynthesis.cancel()
}

export function speak(text: string, lang: string, onMouth: (v: number) => void, onEnd: () => void): void {
  if (!ttsSupported() || !text.trim()) return onEnd()
  stopSpeaking()
  const u = new SpeechSynthesisUtterance(text)
  u.lang = lang === 'de' ? 'de-DE' : 'en-US'
  const voice = window.speechSynthesis.getVoices().find((v) => v.lang.startsWith(lang))
  if (voice) u.voice = voice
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
