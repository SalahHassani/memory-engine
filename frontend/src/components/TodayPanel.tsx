import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { DailyQuestion } from './DailyQuestion'

type Suggestion = { kind: 'review' | 'cards' | 'practice' | 'life_story'; n?: number }
type Today = { day: string; captures: number; streak: number; suggestion: Suggestion | null }

const TARGET: Record<Suggestion['kind'], string> = {
  review: 'dataset',
  cards: 'opinions',
  practice: 'practice',
  life_story: 'lifestory',
}

function goTo(page: string) {
  window.location.hash = `#/${page}`
}

/** Home "Today" panel (Phase 4 spec 6): Daily Question, today's captures, streak and one
 *  suggested 2-minute activity. */
export function TodayPanel() {
  const { t } = useApp()
  const [d, setD] = useState<Today | null>(null)

  const load = () =>
    api
      .get<Today>('/api/daily/today-panel')
      .then(setD)
      .catch(() => {})
  useEffect(() => {
    load()
  }, [])

  return (
    <section className="w-full max-w-2xl space-y-3" aria-labelledby="today-title">
      <div className="card flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 id="today-title" className="font-semibold">
          {t('today.title')}
        </h2>
        {d && (
          <>
            <span className="text-sm">{t('today.captures', { n: d.captures })}</span>
            {d.streak > 0 && <span className="text-sm">🔥 {t('today.streak', { n: d.streak })}</span>}
            {d.suggestion && (
              <button className="btn btn-primary ml-auto" onClick={() => goTo(TARGET[d.suggestion!.kind])}>
                ⏱ {t(`today.sug.${d.suggestion.kind}` as Key, { n: d.suggestion.n ?? 0 })}
              </button>
            )}
          </>
        )}
      </div>
      <DailyQuestion onAnswered={load} />
    </section>
  )
}
