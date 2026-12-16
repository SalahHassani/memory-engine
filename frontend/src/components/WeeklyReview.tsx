import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'

export type Weekly = {
  week_start: string
  week_end: string
  highlights: string[]
  goals: { title: string; entries_this_week: number; next_step: string }[]
  mood_trend: { d: string; mood: string; c: number }[]
  top_memories: string[]
  facts_waiting: number
  examples_waiting: number
  twin_test_due: boolean
  question: string
  answer?: string
}

function WeeklyBody({ w }: { w: Weekly }) {
  const { t } = useApp()
  const moods: Record<string, number> = {}
  for (const m of w.mood_trend) moods[m.mood] = (moods[m.mood] ?? 0) + m.c
  return (
    <div className="space-y-2 text-sm">
      {w.highlights.length > 0 && (
        <div>
          <strong>{t('weekly.highlights')}</strong>
          <ul className="list-disc pl-5">
            {w.highlights.map((h, i) => (
              <li key={i}>{h}</li>
            ))}
          </ul>
        </div>
      )}
      {w.goals.length > 0 && (
        <div>
          <strong>{t('weekly.goals')}</strong>
          <ul className="list-disc pl-5">
            {w.goals.map((g) => (
              <li key={g.title}>{t('weekly.goalLine', { goal: g.title, n: g.entries_this_week })}</li>
            ))}
          </ul>
        </div>
      )}
      {Object.keys(moods).length > 0 && (
        <p>
          <strong>{t('weekly.moods')}</strong>{' '}
          {Object.entries(moods)
            .map(([m, c]) => `${m} ×${c}`)
            .join(', ')}
        </p>
      )}
      {w.top_memories.length > 0 && (
        <p>
          <strong>{t('weekly.memories')}</strong> {w.top_memories.join(' · ')}
        </p>
      )}
      <p className="muted">
        {t('weekly.waiting', { facts: w.facts_waiting, examples: w.examples_waiting })}
        {w.twin_test_due && ` · ${t('weekly.twinDue')}`}
      </p>
    </div>
  )
}

/** Weekly review on the Growth screen: summary of the week + one question from Future Me. */
export function WeeklyReview() {
  const { t } = useApp()
  const [preview, setPreview] = useState<Weekly | null>(null)
  const [past, setPast] = useState<Weekly[]>([])
  const [answer, setAnswer] = useState('')
  const [open, setOpen] = useState(false)
  const load = () =>
    api
      .get<Weekly[]>('/api/daily/weekly/reports')
      .then((r) => setPast(Array.isArray(r) ? r : []))
      .catch(() => {})
  useEffect(() => {
    load()
  }, [])

  async function start() {
    setPreview(await api.get<Weekly>('/api/daily/weekly'))
    setOpen(true)
  }
  async function save() {
    await api.post('/api/daily/weekly', { answer })
    setOpen(false)
    setAnswer('')
    await load()
  }

  return (
    <section className="card space-y-3" aria-labelledby="weekly-h">
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 id="weekly-h" className="font-semibold mr-auto">
          {t('weekly.title')}
        </h2>
        {!open && (
          <button className="btn text-sm" onClick={start}>
            {t('weekly.start')}
          </button>
        )}
      </div>
      {open && preview && (
        <div className="space-y-2">
          <WeeklyBody w={preview} />
          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">🌅 {preview.question}</span>
            <textarea
              className="input"
              rows={2}
              maxLength={4000}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </label>
          <button className="btn btn-primary" onClick={save}>
            {t('weekly.save')}
          </button>
        </div>
      )}
      {past.map((w) => (
        <details key={w.week_start} className="text-sm">
          <summary className="cursor-pointer">
            {w.week_start} – {w.week_end}
          </summary>
          <WeeklyBody w={w} />
          {w.answer && (
            <p className="mt-1">
              <strong>{w.question}</strong> {w.answer}
            </p>
          )}
        </details>
      ))}
    </section>
  )
}
