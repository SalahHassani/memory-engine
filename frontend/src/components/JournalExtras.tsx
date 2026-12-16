import { useEffect, useState } from 'react'
import { api, type Entry } from '../lib/api'
import { useApp } from '../lib/app'

/** "On this day": what I wrote on this date in earlier years (Phase 4 spec 6). */
export function OnThisDay() {
  const { t, lang } = useApp()
  const [items, setItems] = useState<Entry[]>([])
  useEffect(() => {
    api
      .get<{ entries: Entry[] }>('/api/entries-on-this-day')
      .then((r) => setItems(r.entries ?? []))
      .catch(() => {})
  }, [])
  if (!items.length) return null
  const e = items[0]
  const years = new Date().getFullYear() - new Date(e.created_at).getFullYear()
  return (
    <section className="card space-y-1" aria-labelledby="otd-title">
      <h2 id="otd-title" className="text-sm muted">
        🕰 {years === 1 ? t('journal.onThisDay1') : t('journal.onThisDay', { n: years })} ·{' '}
        {new Date(e.created_at).toLocaleDateString(lang, { dateStyle: 'medium' })}
      </h2>
      <p className="whitespace-pre-wrap line-clamp-4">{e.text}</p>
    </section>
  )
}

/** Month grid with how many entries each day has; a click shows that day. */
export function JournalCalendar({ onPick }: { onPick: (day: string) => void }) {
  const { t, lang } = useApp()
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const [days, setDays] = useState<Record<string, number>>({})
  useEffect(() => {
    api
      .get<{ days: Record<string, number> }>(`/api/entries-calendar?month=${month}`)
      .then((r) => setDays(r.days))
      .catch(() => setDays({}))
  }, [month])

  const [y, m] = month.split('-').map(Number)
  const first = new Date(y, m - 1, 1)
  const offset = (first.getDay() + 6) % 7 // Monday first
  const count = new Date(y, m, 0).getDate()
  const shift = (d: number) => {
    const n = new Date(y, m - 1 + d, 1)
    setMonth(`${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}`)
  }
  const weekdays = Array.from({ length: 7 }, (_, i) =>
    new Date(2024, 0, 1 + i).toLocaleDateString(lang, { weekday: 'short' }),
  )
  const max = Math.max(1, ...Object.values(days))
  return (
    <section className="card space-y-2" aria-label={t('journal.view.calendar')}>
      <div className="flex items-center gap-2">
        <button className="btn text-sm" onClick={() => shift(-1)} aria-label={t('journal.prevMonth')}>
          ←
        </button>
        <h2 className="font-medium flex-1 text-center">
          {first.toLocaleDateString(lang, { month: 'long', year: 'numeric' })}
        </h2>
        <button className="btn text-sm" onClick={() => shift(1)} aria-label={t('journal.nextMonth')}>
          →
        </button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-xs">
        {weekdays.map((w) => (
          <div key={w} className="muted">
            {w}
          </div>
        ))}
        {Array.from({ length: offset }, (_, i) => (
          <div key={`e${i}`} />
        ))}
        {Array.from({ length: count }, (_, i) => {
          const day = `${month}-${String(i + 1).padStart(2, '0')}`
          const n = days[day] ?? 0
          return (
            <button
              key={day}
              disabled={!n}
              onClick={() => onPick(day)}
              aria-label={t('journal.dayCount', { day: i + 1, n })}
              className={`rounded-lg py-2 ${n ? 'hover:ring-2 ring-indigo-400' : 'opacity-50'}`}
              style={n ? { background: `rgba(91,110,225,${0.15 + 0.6 * (n / max)})` } : undefined}
            >
              <div>{i + 1}</div>
              {n > 0 && <div className="text-[10px]">{n}</div>}
            </button>
          )
        })}
      </div>
    </section>
  )
}
