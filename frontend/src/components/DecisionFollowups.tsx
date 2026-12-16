import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Followup } from '../lib/decisions'

/** "You chose X. How did it turn out?" Shown on Home when a check-back is due. */
export function DecisionFollowups() {
  const { t } = useApp()
  const [due, setDue] = useState<Followup[]>([])
  const [outcome, setOutcome] = useState('')
  const [matched, setMatched] = useState(50)

  useEffect(() => {
    api
      .get<{ followups: Followup[] }>('/api/decisions/followups/due')
      .then((r) => setDue(r.followups ?? []))
      .catch(() => {})
  }, [])

  const f = due[0]
  if (!f) return null

  async function answer() {
    await api.post(`/api/decisions/followups/${f.id}`, { outcome, matched_expectation: matched / 100 })
    setOutcome('')
    setMatched(50)
    setDue(due.slice(1))
  }

  return (
    <section className="card w-full max-w-xl text-sm" aria-label={t('followup.title')}>
      <p className="font-medium">{t('followup.ask', { option: f.chosen ?? '', question: f.question ?? '' })}</p>
      <textarea
        className="input mt-2 w-full"
        rows={2}
        value={outcome}
        maxLength={4000}
        onChange={(e) => setOutcome(e.target.value)}
        aria-label={t('followup.outcome')}
      />
      <label className="mt-2 flex items-center gap-2">
        <span>{t('followup.matched')}</span>
        <input
          type="range"
          min={0}
          max={100}
          step={10}
          value={matched}
          onChange={(e) => setMatched(Number(e.target.value))}
        />
        <span className="w-12">{matched}%</span>
      </label>
      <div className="mt-2 flex gap-2">
        <button className="btn btn-primary" disabled={!outcome.trim()} onClick={answer}>
          {t('followup.save')}
        </button>
        <button className="btn" onClick={() => setDue(due.slice(1))}>
          {t('followup.later')}
        </button>
      </div>
    </section>
  )
}
