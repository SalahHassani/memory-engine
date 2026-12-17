import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'

export type Costs = {
  days: number
  today_eur: number
  month_eur: number
  period_eur: number
  daily_cap_eur: number
  local_tokens: number
  saved_month_eur?: number
  open_batches?: number
  on_battery?: boolean
  by_day: { day: string; eur: number; tokens: number }[]
  by_feature: { feature: string; eur: number; tokens: number; requests: number; local_requests: number }[]
  by_month: { month: string; eur: number; tokens: number }[]
}

const eur = (n: number) => `€${n < 0.1 ? n.toFixed(3) : n.toFixed(2)}`
const k = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n))

/** Cost dashboard (spec section 8, item 6): tokens and € per day and month, by feature. */
export function CostDashboard() {
  const { t, lang } = useApp()
  const [c, setC] = useState<Costs | null>(null)
  const [hover, setHover] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  useEffect(() => {
    api
      .get<Costs>('/api/settings/costs?days=30')
      .then(setC)
      .catch(() => {})
  }, [])
  if (!c) return <p className="muted text-sm">{t('common.loading')}</p>

  const max = Math.max(c.daily_cap_eur * 0.25, ...c.by_day.map((d) => d.eur), 0.001)
  const W = 600
  const H = 120
  const bw = W / c.by_day.length
  const day = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(lang, { day: 'numeric', month: 'short' })
  const h = hover !== null ? c.by_day[hover] : null

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-4 text-sm">
        <span>
          {t('costs.today')}: <strong>{eur(c.today_eur)}</strong> / {eur(c.daily_cap_eur)}
        </span>
        <span>
          {t('costs.month')}: <strong>{eur(c.month_eur)}</strong>
        </span>
        <span>
          {t('costs.period', { n: c.days })}: <strong>{eur(c.period_eur)}</strong>
        </span>
        {c.local_tokens > 0 && <span className="muted">{t('costs.local', { n: k(c.local_tokens) })}</span>}
        {(c.saved_month_eur ?? 0) > 0 && (
          <span>
            {t('costs.saved')}: <strong>{eur(c.saved_month_eur ?? 0)}</strong>
          </span>
        )}
      </div>
      {((c.open_batches ?? 0) > 0 || c.on_battery) && (
        <p className="text-xs muted" role="status">
          {(c.open_batches ?? 0) > 0 && t('costs.batchesWaiting', { n: c.open_batches ?? 0 })}
          {(c.open_batches ?? 0) > 0 && c.on_battery && ' · '}
          {c.on_battery && t('costs.onBattery')}
        </p>
      )}

      {table ? (
        <table className="text-sm w-full">
          <caption className="sr-only">{t('costs.perDay')}</caption>
          <thead>
            <tr className="text-left muted">
              <th className="font-normal">{t('costs.day')}</th>
              <th className="font-normal text-right">€</th>
              <th className="font-normal text-right">{t('costs.tokens')}</th>
            </tr>
          </thead>
          <tbody>
            {c.by_day
              .filter((d) => d.tokens > 0)
              .map((d) => (
                <tr key={d.day}>
                  <td>{day(d.day)}</td>
                  <td className="text-right tabular-nums">{eur(d.eur)}</td>
                  <td className="text-right tabular-nums">{k(d.tokens)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      ) : (
        <figure className="relative">
          <svg
            viewBox={`0 0 ${W} ${H + 18}`}
            className="w-full h-auto"
            role="img"
            aria-label={t('costs.chartLabel', { n: c.days, total: eur(c.period_eur) })}
            onMouseLeave={() => setHover(null)}
          >
            {[0.5, 1].map((f) => (
              <line key={f} x1={0} x2={W} y1={H - H * f} y2={H - H * f} stroke="currentColor" strokeOpacity={0.08} />
            ))}
            <line x1={0} x2={W} y1={H} y2={H} stroke="currentColor" strokeOpacity={0.2} />
            {c.by_day.map((d, i) => {
              const bh = d.eur > 0 ? Math.max(2, (d.eur / max) * H) : 0
              return (
                <g key={d.day} onMouseEnter={() => setHover(i)}>
                  <rect x={i * bw} y={0} width={bw} height={H} fill="transparent" />
                  {bh > 0 && (
                    <rect
                      x={i * bw + 1}
                      y={H - bh}
                      width={Math.max(1, bw - 2)}
                      height={bh}
                      rx={Math.min(4, (bw - 2) / 2)}
                      fill="var(--color-chart-1)"
                      opacity={hover === null || hover === i ? 1 : 0.5}
                    />
                  )}
                </g>
              )
            })}
            <text x={0} y={H + 14} fontSize={11} fill="currentColor" opacity={0.6}>
              {day(c.by_day[0].day)}
            </text>
            <text x={W} y={H + 14} fontSize={11} fill="currentColor" opacity={0.6} textAnchor="end">
              {day(c.by_day[c.by_day.length - 1].day)}
            </text>
          </svg>
          {h && (
            <div className="absolute top-0 right-0 card !py-1 !px-2 text-xs pointer-events-none" role="status">
              {day(h.day)}: {eur(h.eur)} · {k(h.tokens)} {t('costs.tokens')}
            </div>
          )}
        </figure>
      )}
      <button className="text-sm underline" onClick={() => setTable(!table)}>
        {table ? t('costs.showChart') : t('twin.table')}
      </button>

      <table className="text-sm w-full">
        <caption className="text-left font-medium pb-1">{t('costs.byFeature')}</caption>
        <thead>
          <tr className="text-left muted">
            <th className="font-normal">{t('costs.feature')}</th>
            <th className="font-normal text-right">€</th>
            <th className="font-normal text-right">{t('costs.tokens')}</th>
            <th className="font-normal text-right">{t('costs.requests')}</th>
          </tr>
        </thead>
        <tbody>
          {c.by_feature.length === 0 && (
            <tr>
              <td colSpan={4} className="muted">
                {t('costs.none')}
              </td>
            </tr>
          )}
          {c.by_feature.map((f) => (
            <tr key={f.feature}>
              <td>
                {f.feature}
                {f.local_requests > 0 && <span className="chip ml-1">{t('costs.localChip')}</span>}
              </td>
              <td className="text-right tabular-nums">{eur(f.eur)}</td>
              <td className="text-right tabular-nums">{k(f.tokens)}</td>
              <td className="text-right tabular-nums">{f.requests}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {c.by_month.length > 1 && (
        <p className="text-xs muted">{c.by_month.map((m) => `${m.month}: ${eur(m.eur)}`).join(' · ')}</p>
      )}
    </div>
  )
}
