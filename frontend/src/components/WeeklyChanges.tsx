import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { useCountUp } from '../lib/useCountUp'
import { Button, Card, Skeleton } from './ui'

type Counts = { entries: number; new_facts: number; goals_done: number; files_added: number }
type Upcoming = { date: string; title: string; type: string; secret: boolean }
export type WeeklyCard = {
  week_start: string
  week_end: string
  counts: Counts
  last_week: Counts
  moods: { mood: string; count: number }[]
  mood_trend: 'up' | 'down' | 'same' | null
  goals_done: string[]
  upcoming: Upcoming[]
  guard_new: number
  summary: { text: string; backend: string } | null
}
type SummaryOut = { text: string | null; backend?: string; reason?: string }

const STATS: (keyof Counts)[] = ['entries', 'new_facts', 'goals_done', 'files_added']

function Stat({ k, now, before }: { k: keyof Counts; now: number; before: number }) {
  const { t } = useApp()
  const shown = useCountUp(now)
  const diff = now - before
  return (
    <li className="stat">
      <p className="stat-value">{shown}</p>
      <p className="stat-label">{t(`insights.stat.${k}` as Key)}</p>
      <p className="text-xs muted">
        {diff === 0
          ? t('insights.sameAsLast')
          : t('insights.vsLast', { n: `${diff > 0 ? '+' : '−'}${Math.abs(diff)}` })}
      </p>
    </li>
  )
}

export function WeeklyChanges() {
  const { t, lang } = useApp()
  const [card, setCard] = useState<WeeklyCard | null>(null)
  const [summary, setSummary] = useState<SummaryOut | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.get<WeeklyCard>('/api/insights/weekly').then((c) => {
      setCard(c)
      if (c.summary) setSummary(c.summary)
    })
  }, [])

  const write = async () => {
    setBusy(true)
    try {
      setSummary(await api.post<SummaryOut>('/api/insights/weekly/summary'))
    } finally {
      setBusy(false)
    }
  }

  if (!card) return <Skeleton lines={4} label={t('common.loading')} />
  const fmt = (d: string) =>
    new Date(`${d}T12:00`).toLocaleDateString(lang, { weekday: 'short', day: 'numeric', month: 'short' })
  return (
    <Card title={t('insights.weekTitle', { from: fmt(card.week_start), to: fmt(card.week_end) })}>
      <ul className="stats">
        {STATS.map((k) => (
          <Stat key={k} k={k} now={card.counts[k]} before={card.last_week[k]} />
        ))}
      </ul>
      {card.moods.length > 0 && (
        <p className="text-sm">
          {t('insights.moods', { moods: card.moods.map((m) => m.mood).join(', ') })}
          {card.mood_trend && <span className="muted"> · {t(`insights.trend.${card.mood_trend}` as Key)}</span>}
        </p>
      )}
      {card.goals_done.length > 0 && (
        <p className="text-sm">{t('insights.goalsDone', { goals: card.goals_done.join(', ') })}</p>
      )}
      {card.guard_new > 0 && (
        <p className="text-sm">
          <a href="#/settings/privacy">{t('insights.guardNew', { n: card.guard_new })}</a>
        </p>
      )}
      {card.upcoming.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-semibold">{t('insights.comingUp')}</h3>
          <ul className="space-y-0.5 text-sm">
            {card.upcoming.map((u, i) => (
              <li key={i} className="flex gap-3">
                <span className="w-24 shrink-0 font-mono text-xs leading-6 muted">{fmt(u.date)}</span>
                <span>{u.secret ? t('insights.secretItem') : u.title}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="border-t border-[var(--color-line)] pt-3 space-y-2">
        {summary?.text ? (
          <>
            <p className="text-[0.95rem]">{summary.text}</p>
            <p className="text-xs muted">
              {t(summary.backend === 'claude' ? 'insights.byClaude' : 'insights.byLocal')}
            </p>
          </>
        ) : (
          <p className="text-sm muted">
            {summary?.reason ? t(`insights.reason.${summary.reason}` as Key) : t('insights.summaryIntro')}
          </p>
        )}
        <Button size="sm" busy={busy} onClick={write}>
          {summary?.text ? t('insights.rewrite') : t('insights.write')}
        </Button>
      </div>
    </Card>
  )
}
