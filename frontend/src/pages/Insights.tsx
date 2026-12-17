import { useEffect, useMemo, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { EmptyState, Skeleton } from '../components/ui'
import { WeeklyChanges } from '../components/WeeklyChanges'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { calm, rise } from '../lib/motion'

type Kind = 'entry' | 'file' | 'date' | 'guard'
type Item = {
  kind: Kind
  id: number | string
  at: string
  day: string
  type: string
  title: string
  secret?: boolean
  mood?: string | null
  suggested?: boolean
  source?: string
  status?: string
}
const KINDS: Kind[] = ['entry', 'file', 'date', 'guard']
const ICON: Record<Kind, string> = { entry: '📓', file: '📄', date: '📅', guard: '🛡️' }
const LINK: Partial<Record<Kind, string>> = { entry: '#/journal', guard: '#/settings/privacy' }

const iso = (d: Date) => d.toLocaleDateString('sv-SE') // YYYY-MM-DD in local time
const shift = (day: string, days: number) => {
  const d = new Date(`${day}T12:00`)
  d.setDate(d.getDate() + days)
  return iso(d)
}

export function Insights() {
  const { t, lang } = useApp()
  const reduce = useReducedMotion()
  const today = iso(new Date())
  const [kinds, setKinds] = useState<Set<Kind>>(new Set(KINDS))
  const [from, setFrom] = useState(shift(today, -30))
  const to = shift(today, 30)
  const [items, setItems] = useState<Item[] | null>(null)

  const kindList = [...kinds].join(',')
  useEffect(() => {
    let live = true
    const q = new URLSearchParams({ from, to, kinds: kindList })
    api.get<{ items: Item[] }>(`/api/insights/timeline?${q}`).then((r) => {
      if (live) setItems(r.items)
    })
    return () => {
      live = false
    }
  }, [from, to, kindList])

  const days = useMemo(() => {
    const out: [string, Item[]][] = []
    for (const it of items ?? []) {
      const last = out[out.length - 1]
      if (last && last[0] === it.day) last[1].push(it)
      else out.push([it.day, [it]])
    }
    return out
  }, [items])

  const toggle = (k: Kind) =>
    setKinds((s) => {
      const n = new Set(s)
      if (n.has(k) && n.size > 1) n.delete(k)
      else n.add(k)
      return n
    })
  const dayLabel = (d: string) =>
    d === today
      ? t('insights.today')
      : new Date(`${d}T12:00`).toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('insights.title')}</h1>
      <WeeklyChanges />

      <section aria-labelledby="tl-title" className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="tl-title" className="mr-auto text-lg font-semibold">
            {t('insights.timeline')}
          </h2>
          <div role="group" aria-label={t('insights.show')} className="flex flex-wrap gap-1">
            {KINDS.map((k) => (
              <button
                key={k}
                type="button"
                className="btn btn-sm"
                aria-pressed={kinds.has(k)}
                onClick={() => toggle(k)}
              >
                <span aria-hidden>{ICON[k]}</span> {t(`insights.kind.${k}` as Key)}
              </button>
            ))}
          </div>
        </div>

        {items === null ? (
          <Skeleton lines={6} label={t('common.loading')} />
        ) : items.length === 0 ? (
          <EmptyState icon="🗓️" title={t('insights.empty')} />
        ) : (
          <ol className="timeline">
            {days.map(([day, list]) => (
              <li key={day} className={`timeline-day ${day > today ? 'is-future' : ''}`}>
                <h3 className="timeline-date">
                  {dayLabel(day)}
                  {day > today && <span className="chip ml-2 text-xs">{t('insights.upcoming')}</span>}
                </h3>
                <ul className="space-y-1.5">
                  {list.map((it, i) => (
                    <motion.li
                      key={`${it.kind}-${it.id}`}
                      className={`timeline-item kind-${it.kind}`}
                      variants={calm(rise, reduce)}
                      initial="hidden"
                      animate="show"
                      transition={{ delay: Math.min(i, 6) * 0.03 }}
                    >
                      <span aria-hidden className="timeline-icon">
                        {ICON[it.kind]}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="break-words">
                          {it.secret && it.kind === 'entry' ? (
                            <span className="muted">🔒 {t('insights.secretEntry')}</span>
                          ) : LINK[it.kind] ? (
                            <a href={LINK[it.kind]}>{it.title || t(`insights.kind.${it.kind}` as Key)}</a>
                          ) : (
                            it.title
                          )}
                        </p>
                        <p className="text-xs muted">
                          {t(`insights.kind.${it.kind}` as Key)}
                          {it.kind === 'guard' && ` · ${it.type}`}
                          {it.mood && ` · ${it.mood}`}
                          {it.source && ` · ${it.source}`}
                          {it.suggested && ` · ${t('insights.suggested')}`}
                        </p>
                      </div>
                    </motion.li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        )}
        {items !== null && (
          <button type="button" className="btn btn-sm" onClick={() => setFrom(shift(from, -30))}>
            {t('insights.older')}
          </button>
        )}
      </section>
    </div>
  )
}
