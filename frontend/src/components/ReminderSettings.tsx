import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { ReminderSettings as R } from '../lib/reminders'

const DAYS = [0, 1, 2, 3, 4, 5, 6]

export function ReminderSettings() {
  const { t } = useApp()
  const [r, setR] = useState<R | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api
      .get<R>('/api/reminders')
      .then(setR)
      .catch(() => {})
  }, [])
  if (!r) return null

  async function save(next: R) {
    setError('')
    try {
      setR(await api.put<R>('/api/reminders', next))
    } catch (e) {
      setError((e as Error).message)
    }
  }
  async function toggle(on: boolean) {
    if (on && typeof Notification !== 'undefined' && Notification.permission === 'default')
      await Notification.requestPermission()
    await save({ ...r!, enabled: on })
  }

  return (
    <div className="grid gap-3 sm:grid-cols-3 text-sm">
      <label className="flex gap-2 items-start sm:col-span-3">
        <input type="checkbox" className="mt-1" checked={r.enabled} onChange={(e) => toggle(e.target.checked)} />
        {t('reminders.enable')}
      </label>
      {(['morning', 'evening', 'weekly'] as const).map((k) => (
        <label key={k}>
          {t(`reminders.${k}`)}
          <input
            className="input mt-1"
            type="time"
            value={r[k] ?? ''}
            onChange={(e) => save({ ...r, [k]: e.target.value || null })}
          />
        </label>
      ))}
      <fieldset className="sm:col-span-3 flex flex-wrap gap-3">
        <legend>{t('reminders.quietDays')}</legend>
        {DAYS.map((d) => (
          <label key={d} className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={r.quiet_days.includes(d)}
              onChange={(e) =>
                save({
                  ...r,
                  quiet_days: e.target.checked ? [...r.quiet_days, d] : r.quiet_days.filter((x) => x !== d),
                })
              }
            />
            {t(`reminders.day${d}` as 'reminders.day0')}
          </label>
        ))}
      </fieldset>
      <p className="muted sm:col-span-3">{t('reminders.note')}</p>
      {error && (
        <p role="alert" className="text-danger-text sm:col-span-3">
          {error}
        </p>
      )}
    </div>
  )
}
