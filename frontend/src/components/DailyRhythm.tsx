import { useEffect, useState } from 'react'
import { api, type Report } from '../lib/api'
import { useApp } from '../lib/app'

type Morning = {
  question: string
  goal_steps: { goal: string; next_step: string }[]
  yesterday: Report | null
  done: boolean
}
type Evening = { questions: string[]; done: boolean }

/** Which card fits the time of day: morning check-in before noon, evening reflection from 17:00. */
export function rhythmSlot(hour: number): 'morning' | 'evening' | null {
  if (hour >= 5 && hour < 12) return 'morning'
  if (hour >= 17) return 'evening'
  return null
}

/** Morning check-in and evening reflection on Home (Phase 3 spec section 5). Optional, dismissable. */
export function DailyRhythm({ now = new Date() }: { now?: Date }) {
  const { t } = useApp()
  const slot = rhythmSlot(now.getHours())
  const [morning, setMorning] = useState<Morning | null>(null)
  const [evening, setEvening] = useState<Evening | null>(null)
  const [text, setText] = useState('')
  const [answers, setAnswers] = useState<string[]>([])
  const [done, setDone] = useState('')
  const [hidden, setHidden] = useState(false)

  useEffect(() => {
    if (slot === 'morning')
      api
        .get<Morning>('/api/daily/morning')
        .then((m) => m?.question && setMorning(m))
        .catch(() => {})
    if (slot === 'evening')
      api
        .get<Evening>('/api/daily/evening')
        .then((e) => {
          if (!e?.questions) return
          setEvening(e)
          setAnswers(e.questions.map(() => ''))
        })
        .catch(() => {})
  }, [slot])

  if (hidden) return null
  if (done)
    return (
      <p className="card w-full max-w-xl text-sm" role="status">
        {done}
      </p>
    )

  if (slot === 'morning' && morning && !morning.done)
    return (
      <section className="card w-full max-w-xl space-y-2 text-sm" aria-label={t('rhythm.morning')}>
        <h2 className="font-semibold">☀️ {t('rhythm.morning')}</h2>
        {morning.goal_steps.length > 0 && (
          <ul className="list-disc pl-5">
            {morning.goal_steps.map((g) => (
              <li key={g.goal}>
                <strong>{g.goal}:</strong> {g.next_step}
              </li>
            ))}
          </ul>
        )}
        {morning.yesterday && (
          <p className="muted">
            {t('rhythm.yesterday', {
              n: morning.yesterday.learned_count,
              streak: morning.yesterday.streak_days,
            })}
          </p>
        )}
        <label className="flex flex-col gap-1">
          <span>{morning.question}</span>
          <input className="input" value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} />
        </label>
        <div className="flex gap-2">
          <button
            className="btn btn-primary"
            disabled={!text.trim()}
            onClick={async () => {
              await api.post('/api/daily/checkin', { text })
              setDone(t('rhythm.checkinSaved'))
            }}
          >
            {t('common.save')}
          </button>
          <button className="btn" onClick={() => setHidden(true)}>
            {t('rhythm.skip')}
          </button>
        </div>
      </section>
    )

  if (slot === 'evening' && evening && !evening.done)
    return (
      <section className="card w-full max-w-xl space-y-2 text-sm" aria-label={t('rhythm.evening')}>
        <h2 className="font-semibold">🌙 {t('rhythm.evening')}</h2>
        {evening.questions.map((q, i) => (
          <label key={i} className="flex flex-col gap-1">
            <span>{q}</span>
            <textarea
              className="input"
              rows={2}
              maxLength={4000}
              value={answers[i] ?? ''}
              onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))}
            />
          </label>
        ))}
        <div className="flex gap-2">
          <button
            className="btn btn-primary"
            disabled={!answers.some((a) => a.trim())}
            onClick={async () => {
              const r = await api.post<{ summary: string }>('/api/daily/reflection', {
                answers: evening.questions.map((q, i) => ({ question: q, answer: answers[i] ?? '' })),
              })
              setDone(r.summary)
            }}
          >
            {t('rhythm.finish')}
          </button>
          <button className="btn" onClick={() => setHidden(true)}>
            {t('rhythm.skip')}
          </button>
        </div>
      </section>
    )
  return null
}
