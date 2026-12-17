import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

type GuardEvent = {
  id: number
  detected_at: string
  severity: 'info' | 'warning' | 'high'
  check_name: string
  title: string
  detail: string
  path: string | null
  status: string
}
type GuardStatus = { installed: boolean; last_run: number | null; watched_folders: number; new_alerts: number }

/** Phase 5: alerts from the guard. `home` shows new alerts only; `settings` shows status + history. */
export function GuardAlerts({ mode }: { mode: 'home' | 'settings' }) {
  const { t } = useApp()
  const [events, setEvents] = useState<GuardEvent[]>([])
  const [status, setStatus] = useState<GuardStatus | null>(null)

  const load = () => {
    api
      .get<{ events: GuardEvent[] }>(`/api/guard/events${mode === 'home' ? '?status=new' : ''}`)
      .then((r) => setEvents(r?.events ?? []))
      .catch(() => {})
    if (mode === 'settings')
      api
        .get<GuardStatus>('/api/guard/status')
        .then((r) => setStatus(r ?? null))
        .catch(() => {})
  }
  useEffect(load, [mode])

  async function act(id: number, action: 'seen' | 'this_was_me' | 'dismissed') {
    await api.post(`/api/guard/events/${id}`, { action })
    load()
  }

  const advice = (e: GuardEvent) => t(`guard.advice.${e.check_name}` as Key)
  const list = (
    <ul className="space-y-2">
      {events.map((e) => (
        <li
          key={e.id}
          className={`rounded-lg border p-2 ${e.severity === 'high' ? 'border-danger-500' : 'border-warn-500/60'}`}
        >
          <p className="font-medium">
            {e.severity === 'high' ? '⚠ ' : ''}
            {t(`guard.title.${e.check_name}` as Key)}
          </p>
          <p className="muted break-all">{e.detail}</p>
          <p className="muted">{advice(e)}</p>
          <p className="text-xs muted">
            {e.detected_at.replace('T', ' ').slice(0, 16)} · {t(`guard.status.${e.status}` as Key)}
          </p>
          {e.status === 'new' && (
            <div className="mt-1 flex flex-wrap gap-3">
              <button type="button" className="underline" onClick={() => void act(e.id, 'this_was_me')}>
                {t('guard.thisWasMe')}
              </button>
              <button type="button" className="underline" onClick={() => void act(e.id, 'seen')}>
                {t('guard.seen')}
              </button>
              <button type="button" className="underline muted" onClick={() => void act(e.id, 'dismissed')}>
                {t('guard.dismiss')}
              </button>
            </div>
          )}
        </li>
      ))}
    </ul>
  )

  if (mode === 'home') {
    if (!events.length) return null
    return (
      <section className="card w-full max-w-xl text-sm" role="alert" aria-label={t('guard.title')}>
        <p className="font-medium mb-1">{t('guard.newAlerts', { n: String(events.length) })}</p>
        {list}
      </section>
    )
  }
  return (
    <div className="text-sm space-y-2">
      <p className="muted">{t('guard.text')}</p>
      {status && !status.installed && <p className="font-mono">make install-guard</p>}
      {status?.installed && (
        <p className="muted">
          {t('guard.running', {
            n: String(status.watched_folders),
            when: status.last_run ? new Date(status.last_run * 1000).toLocaleString() : '–',
          })}
        </p>
      )}
      {events.length ? list : <p className="muted">{t('guard.none')}</p>}
      <p className="muted">{t('guard.limits')}</p>
    </div>
  )
}
