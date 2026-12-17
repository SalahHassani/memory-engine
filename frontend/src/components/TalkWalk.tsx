import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { Recorder } from '../lib/recorder'

const MAX_MS = 30 * 60 * 1000

/** Talk walk: one long free-talk recording (up to 30 minutes). Transcribed locally,
 * then split into one entry per topic. */
export function TalkWalkButton({ onSaved, onError }: { onSaved: () => void; onError: (m: string) => void }) {
  const { t } = useApp()
  const rec = useRef(new Recorder())
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [now, setNow] = useState(0)

  async function stop() {
    setStartedAt(null)
    const blob = await rec.current.stop()
    const fd = new FormData()
    fd.append('audio', blob, 'walk.webm')
    try {
      await api.post('/api/entries/talk-walk', fd)
      onSaved()
    } catch (e) {
      onError((e as Error).message)
    }
  }

  useEffect(() => {
    if (startedAt === null) return
    const id = window.setInterval(() => {
      const n = Date.now()
      setNow(n)
      if (n - startedAt >= MAX_MS) stop()
    }, 1000)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startedAt])

  async function start() {
    try {
      await rec.current.start()
      const n = Date.now()
      setNow(n)
      setStartedAt(n)
    } catch {
      onError(t('home.micDenied'))
    }
  }

  const secs = startedAt ? Math.floor((now - startedAt) / 1000) : 0
  const clock = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`
  return (
    <button
      type="button"
      className={`btn ${startedAt ? 'btn-danger' : ''}`}
      onClick={() => (startedAt ? stop() : start())}
      disabled={!Recorder.supported()}
      aria-pressed={!!startedAt}
      title={t('walk.hint')}
    >
      {startedAt ? `⏹ ${t('walk.stop')} ${clock} / 30:00` : `🚶 ${t('walk.start')}`}
    </button>
  )
}
