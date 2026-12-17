import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'

type Stats = { events: number; first: string | null; last: string | null }
type Result = { added: number; future_skipped: number; duplicates: number; found: number }

/** Import past calendar events from an .ics file (no sync, nothing fetched). */
export function CalendarImport() {
  const { t } = useApp()
  const [stats, setStats] = useState<Stats | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState('')

  const load = () =>
    api
      .get<Stats>('/api/calendar/stats')
      .then(setStats)
      .catch(() => {})
  useEffect(() => {
    load()
  }, [])

  async function upload(file: File | undefined) {
    if (!file) return
    setError('')
    const fd = new FormData()
    fd.append('file', file, 'calendar.ics')
    try {
      setResult(await api.post<Result>('/api/calendar/import', fd))
      load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <section className="card space-y-3" aria-labelledby="imp-cal">
      <h2 id="imp-cal" className="font-medium">
        📅 {t('cal.title')}
      </h2>
      <p className="text-sm muted">{t('cal.intro')}</p>
      <label className="btn inline-block cursor-pointer">
        {t('cal.choose')}
        <input
          type="file"
          accept=".ics,text/calendar"
          className="sr-only"
          onChange={(e) => upload(e.target.files?.[0])}
        />
      </label>
      {result && (
        <p role="status" className="text-sm">
          {t('cal.result', { added: result.added, future: result.future_skipped, dupes: result.duplicates })}
        </p>
      )}
      {stats && stats.events > 0 && (
        <p className="text-sm muted">
          {t('cal.stats', {
            n: stats.events,
            first: stats.first?.slice(0, 10) ?? '',
            last: stats.last?.slice(0, 10) ?? '',
          })}
        </p>
      )}
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}
    </section>
  )
}
