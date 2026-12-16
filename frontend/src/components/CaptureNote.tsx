import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'

type InboxStatus = {
  files: number
  waiting: number
  failed: number
  processed_unseen: number
  phone_old_files: number
}

/** "3 new captures processed": quick captures from the hotkey, CLI or phone that arrived
 * (often while the app was locked) and are now entries. */
export function CaptureNote({ intervalMs = 15_000 }: { intervalMs?: number }) {
  const { t } = useApp()
  const [n, setN] = useState(0)
  const [old, setOld] = useState(0)

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const s = await api.get<InboxStatus>('/api/capture/status')
        if (!alive) return
        setN(s.processed_unseen)
        setOld(s.phone_old_files ?? 0)
      } catch {
        /* locked: try again later */
      }
    }
    tick()
    const id = window.setInterval(tick, intervalMs)
    return () => {
      alive = false
      window.clearInterval(id)
    }
  }, [intervalMs])

  if (!n && !old) return null
  if (!n)
    return (
      <div role="status" className="max-w-5xl mx-auto mt-3 px-4">
        <div className="card flex items-center gap-3 py-2">
          <span aria-hidden>⚠️</span>
          <span className="flex-1 text-sm">{t('capture.phoneOld', { n: old })}</span>
          <a className="btn text-sm" href="#/settings">
            {t('nav.settings')}
          </a>
        </div>
      </div>
    )
  const dismiss = async () => {
    setN(0)
    await api.post('/api/capture/seen').catch(() => undefined)
  }
  return (
    <div role="status" className="max-w-5xl mx-auto mt-3 px-4">
      <div className="card flex items-center gap-3 py-2">
        <span aria-hidden>📥</span>
        <span className="flex-1 text-sm">{t(n === 1 ? 'capture.processedOne' : 'capture.processed', { n })}</span>
        <a className="btn text-sm" href="#/journal" onClick={dismiss}>
          {t('capture.show')}
        </a>
        <button className="btn text-sm" onClick={dismiss} aria-label={t('capture.dismiss')}>
          ✕
        </button>
      </div>
    </div>
  )
}
