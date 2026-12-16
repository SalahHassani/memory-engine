import { useEffect, useRef } from 'react'
import { api } from './api'
import { Recorder } from './recorder'

/** Saying one of these while the twin talks interrupts it. */
export const STOP_WORDS = /\b(stop|stopp|halt)\b/i
export type Partial = { text: string; speech: boolean; ended: boolean; vad: boolean }
type Rec = Pick<Recorder, 'start' | 'stop' | 'snapshot'>

export async function postPartial(blob: Blob): Promise<Partial> {
  const fd = new FormData()
  fd.append('audio', blob, 'live.webm')
  return api.post<Partial>('/api/stt/partial', fd)
}

type Options = {
  enabled: boolean
  /** 'listen' = waiting for the user's turn, 'barge' = twin is speaking (listen for "stop"), null = busy */
  phase: 'listen' | 'barge' | null
  onLive: (text: string) => void
  onUtterance: (audio: Blob) => void
  onStopWord: () => void
  onTimeout: () => void
}
type Deps = {
  makeRecorder?: () => Rec
  post?: (b: Blob) => Promise<Partial>
  intervalMs?: number
  silenceTimeoutMs?: number
  now?: () => number
}

/** Hands-free conversation (Phase 3 spec section 3): local Whisper captions every ~1 s,
 * local Silero VAD decides when the user stopped talking, "Stop"/"Halt" interrupts,
 * and it switches itself off after 60 s without speech. */
export function useHandsFree(o: Options, d: Deps = {}) {
  const cb = useRef(o)
  useEffect(() => {
    cb.current = o
  })
  const lastSpeech = useRef(0)
  const { enabled, phase } = o
  useEffect(() => {
    if (enabled) lastSpeech.current = (d.now ?? Date.now)()
  }, [enabled]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!enabled || !phase) return
    const now = d.now ?? Date.now
    const post = d.post ?? postPartial
    const rec = (d.makeRecorder ?? (() => new Recorder()))()
    let alive = true
    let busy = false
    let timer: number | undefined
    const tick = async () => {
      if (!alive || busy) return
      if (now() - lastSpeech.current > (d.silenceTimeoutMs ?? 60_000)) {
        alive = false
        cb.current.onTimeout()
        return
      }
      const blob = rec.snapshot()
      if (blob.size < 2000) return
      busy = true
      try {
        const r = await post(blob)
        if (!alive) return
        if (r.speech) lastSpeech.current = now()
        if (phase === 'barge') {
          if (STOP_WORDS.test(r.text)) cb.current.onStopWord()
        } else {
          cb.current.onLive(r.text)
          if (r.ended) {
            alive = false
            window.clearInterval(timer)
            cb.current.onUtterance(await rec.stop())
          }
        }
      } catch {
        /* transient: try again next tick */
      } finally {
        busy = false
      }
    }
    rec
      .start()
      .then(() => {
        if (alive) timer = window.setInterval(tick, d.intervalMs ?? 1000)
      })
      .catch(() => cb.current.onTimeout())
    return () => {
      const wasAlive = alive
      alive = false
      window.clearInterval(timer)
      if (wasAlive) rec.stop().catch(() => {}) // discard: this audio is never sent
    }
  }, [enabled, phase]) // eslint-disable-line react-hooks/exhaustive-deps
}
