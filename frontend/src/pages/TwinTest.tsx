import { useCallback, useEffect, useLayoutEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { PickResult, TwinRun, TwinSummary } from '../lib/twin'

const pct = (v: number | null | undefined) => (v == null ? '–' : `${Math.round(v * 100)}%`)

export function TwinTest() {
  const { t } = useApp()
  const [summary, setSummary] = useState<TwinSummary | null>(null)
  const [run, setRun] = useState<TwinRun | null>(null)
  const [reveal, setReveal] = useState<{ choice: number; res: PickResult } | null>(null)
  const [error, setError] = useState('')

  const loadSummary = useCallback(() => api.get<TwinSummary>('/api/twin/summary').then(setSummary), [])
  const loadRun = useCallback((id: number) => api.get<TwinRun>(`/api/twin/runs/${id}`).then(setRun), [])
  useEffect(() => {
    loadSummary().then(() => undefined)
  }, [loadSummary])
  useEffect(() => {
    if (summary?.open_run && !run) loadRun(summary.open_run.id)
  }, [summary, run, loadRun])
  useEffect(() => {
    if (run?.status !== 'preparing') return
    const id = window.setInterval(() => loadRun(run.id), 1500)
    return () => window.clearInterval(id)
  }, [run, loadRun])

  async function start(source: 'twin' | 'me_now' = 'twin') {
    setError('')
    try {
      const r = await api.post<TwinRun>('/api/twin/runs', { source })
      await loadRun(r.id)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const pick = useCallback(
    async (choice: number) => {
      if (!run?.next || reveal) return
      const res = await api.post<PickResult>(`/api/twin/runs/${run.id}/pick`, { item_id: run.next.item_id, choice })
      setReveal({ choice, res })
    },
    [run, reveal],
  )

  function next() {
    if (!reveal || !run) return
    setRun({ ...reveal.res.run, next: reveal.res.next, progress: 1 })
    setReveal(null)
    if (reveal.res.done) loadSummary()
  }

  async function cancel() {
    if (!run) return
    await api.post(`/api/twin/runs/${run.id}/cancel`)
    setRun(null)
    loadSummary()
  }

  async function finishEarly() {
    if (!run) return
    setRun({ ...(await api.post<TwinRun>(`/api/twin/runs/${run.id}/finish`)), next: null })
    loadSummary()
  }

  // Layout effect: the listener for the pair on screen is attached in the same commit that
  // shows it, so a key pressed right away is never lost.
  useLayoutEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && /INPUT|TEXTAREA/.test(e.target.tagName)) return
      if (!reveal && (e.key === '1' || e.key === 'ArrowLeft')) pick(0)
      else if (!reveal && (e.key === '2' || e.key === 'ArrowRight')) pick(1)
      else if (reveal && (e.key === 'Enter' || e.key === ' ')) next()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const pair = run?.next
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline gap-3">
        <h1 className="text-xl font-semibold mr-auto">{t('twin.title')}</h1>
        {summary && (
          <span className="text-lg">
            {t('twin.score')}: <strong className="tabular-nums">{summary.score ?? '–'}</strong>/100
          </span>
        )}
      </div>
      <p className="muted text-sm max-w-2xl">{t('twin.intro')}</p>

      {!run || run.status === 'done' || run.status === 'cancelled' || run.status === 'failed' ? (
        <section className="card space-y-3">
          {run?.status === 'done' && <Result run={run} />}
          {run?.status === 'failed' && (
            <p role="alert" className="text-danger-text text-sm">
              {run.error}
            </p>
          )}
          {summary && (
            <p className="text-sm">
              {summary.last_test
                ? t(summary.due ? 'twin.due' : 'twin.notDue', { date: summary.last_test })
                : t('twin.first')}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" onClick={() => start()} disabled={summary ? !summary.can_start : true}>
              {t('twin.start')}
            </button>
            <button
              className="btn"
              onClick={() => start('me_now')}
              disabled={summary ? !summary.can_start : true}
              title={t('twin.meNowHint')}
            >
              {t('twin.startMeNow')}
            </button>
          </div>
          {summary?.me_now_score != null && (
            <p className="text-sm">{t('twin.meNowScore', { n: summary.me_now_score })}</p>
          )}
          {summary && !summary.can_start && (
            <p className="text-sm muted">{t('twin.needMore', { n: summary.approved_examples })}</p>
          )}
          {error && (
            <p role="alert" className="text-danger-text text-sm">
              {error}
            </p>
          )}
        </section>
      ) : run.status === 'preparing' ? (
        <section className="card space-y-3" aria-busy="true">
          <p>{t('twin.preparing')}</p>
          <div
            className="h-1.5 rounded-full bg-steel-950/10 overflow-hidden"
            role="progressbar"
            aria-label={t('twin.preparing')}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(run.progress * 100)}
          >
            <div className="h-full bg-accent-500" style={{ width: `${Math.round(run.progress * 100)}%` }} />
          </div>
          <button className="btn" onClick={cancel}>
            {t('twin.cancel')}
          </button>
        </section>
      ) : pair ? (
        <section className="card space-y-4" aria-labelledby="twin-q">
          <p className="text-xs muted">{t('twin.left', { n: pair.left })}</p>
          <h2 id="twin-q" className="text-lg">
            {pair.question}
          </h2>
          <p className="text-sm font-medium">{t('twin.whichIsYours')}</p>
          <div className="grid sm:grid-cols-2 gap-3">
            {pair.answers.map((a, i) => {
              const mine = reveal && reveal.res.real_index === i
              const chosen = reveal && reveal.choice === i
              return (
                <button
                  key={i}
                  className={`text-left rounded-xl border p-4 space-y-2 ${
                    !reveal
                      ? 'border-[var(--color-line)] hover:border-accent-400'
                      : mine
                        ? 'border-ok-500 bg-ok-50 dark:bg-ok-950/40'
                        : 'border-[var(--color-line)] opacity-80'
                  }`}
                  onClick={() => pick(i)}
                  disabled={!!reveal}
                  aria-pressed={!!chosen}
                >
                  <span className="chip">{i === 0 ? 'A · 1' : 'B · 2'}</span>
                  <p>{a}</p>
                  {reveal && <p className="text-sm font-medium">{mine ? t('twin.yours') : t('twin.twins')}</p>}
                </button>
              )
            })}
          </div>
          {reveal ? (
            <div className="flex flex-wrap items-center gap-3" role="status">
              <p className="mr-auto">{reveal.res.fooled ? t('twin.fooled') : t('twin.found')}</p>
              <button className="btn btn-primary" onClick={next} autoFocus>
                {reveal.res.done ? t('twin.seeResult') : t('twin.next')}
              </button>
            </div>
          ) : (
            <div className="flex gap-2">
              <p className="text-xs muted mr-auto">{t('twin.keys')}</p>
              <button className="btn text-sm" onClick={finishEarly}>
                {t('twin.finish')}
              </button>
            </div>
          )}
        </section>
      ) : null}

      {summary && summary.history.length > 0 && (
        <section className="card space-y-2">
          <h2 className="font-medium">{t('growth.chart')}</h2>
          <TwinChart points={summary.history} />
        </section>
      )}
    </div>
  )
}

function Result({ run }: { run: TwinRun }) {
  const { t } = useApp()
  return (
    <div className="space-y-2" role="status">
      <p className="text-lg">
        {t('twin.resultScore')} <strong>{run.twin_score ?? '–'}</strong>/100
      </p>
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
        <div>
          <dt className="muted">{t('twin.fooledRate')}</dt>
          <dd>
            {pct(run.fooled_rate)} ({run.fooled}/{run.answered})
          </dd>
        </div>
        <div>
          <dt className="muted">{t('twin.meaning')}</dt>
          <dd>{pct(run.auto_meaning)}</dd>
        </div>
        <div>
          <dt className="muted">{t('twin.style')}</dt>
          <dd>{pct(run.auto_style)}</dd>
        </div>
        <div>
          <dt className="muted">{t('twin.facts')}</dt>
          <dd>{pct(run.auto_facts)}</dd>
        </div>
      </dl>
      <p className="text-xs muted">{t('twin.target')}</p>
    </div>
  )
}

export function TwinChart({ points }: { points: TwinChartPoint[] }) {
  const { t } = useApp()
  const [hover, setHover] = useState<number | null>(null)
  const w = 600
  const h = 180
  const pad = { l: 34, r: 12, t: 12, b: 26 }
  const x = (i: number) =>
    pad.l + (points.length < 2 ? (w - pad.l - pad.r) / 2 : (i / (points.length - 1)) * (w - pad.l - pad.r))
  const y = (v: number) => pad.t + (1 - v / 100) * (h - pad.t - pad.b)
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(p.twin_score)}`).join(' ')
  const day = (p: TwinChartPoint) => (p.finished_at || p.created_at).slice(0, 10)
  return (
    <div className="relative max-w-2xl">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={t('growth.chart')}>
        {[0, 25, 50, 75, 100].map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={w - pad.r} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity="0.1" />
            <text x={pad.l - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="currentColor" opacity="0.6">
              {v}
            </text>
          </g>
        ))}
        {points.length > 1 && <path d={d} fill="none" stroke="var(--color-chart-1)" strokeWidth="2" />}
        {points.map((p, i) => (
          <g key={p.id} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <circle cx={x(i)} cy={y(p.twin_score)} r="14" fill="transparent" />
            <circle
              cx={x(i)}
              cy={y(p.twin_score)}
              r="4.5"
              fill="var(--color-chart-1)"
              stroke="var(--color-card)"
              strokeWidth="2"
            />
          </g>
        ))}
        {points.length > 0 && (
          <>
            <text x={x(0)} y={h - 6} fontSize="11" fill="currentColor" opacity="0.6" textAnchor="start">
              {day(points[0])}
            </text>
            {points.length > 1 && (
              <text x={x(points.length - 1)} y={h - 6} fontSize="11" fill="currentColor" opacity="0.6" textAnchor="end">
                {day(points[points.length - 1])}
              </text>
            )}
          </>
        )}
      </svg>
      {hover !== null && (
        <div
          className="absolute pointer-events-none card !p-2 text-xs"
          style={{ left: `${(x(hover) / w) * 100}%`, top: 0, transform: 'translateX(-50%)' }}
        >
          <div className="font-medium">{day(points[hover])}</div>
          <div>
            {t('twin.score')}: {points[hover].twin_score}
          </div>
          {points[hover].fooled_rate != null && (
            <div>
              {t('twin.fooledRate')}: {pct(points[hover].fooled_rate)}
            </div>
          )}
        </div>
      )}
      <details className="text-sm mt-2">
        <summary className="cursor-pointer muted">{t('twin.table')}</summary>
        <table className="mt-2 text-left">
          <thead>
            <tr>
              <th className="pr-4">{t('twin.date')}</th>
              <th className="pr-4">{t('twin.score')}</th>
              <th>{t('twin.fooledRate')}</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.id}>
                <td className="pr-4">{day(p)}</td>
                <td className="pr-4 tabular-nums">{p.twin_score}</td>
                <td className="tabular-nums">{pct(p.fooled_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}

type TwinChartPoint = {
  id: number
  created_at: string
  finished_at: string | null
  twin_score: number
  fooled_rate: number | null
}
