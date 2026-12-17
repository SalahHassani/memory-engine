import { useEffect, useState } from 'react'
import type { TwinSummary } from '../lib/twin'
import { TwinChart } from './TwinTest'
import { api, type Report } from '../lib/api'
import { useApp } from '../lib/app'
import { EmptyState } from '../components/ui'
import { WeeklyReview } from '../components/WeeklyReview'

type Process = { day: string; steps: Record<string, Record<string, unknown>>; report: Report }

export function ReportCard({ r, onChange }: { r: Report; onChange?: () => void }) {
  const { t } = useApp()
  const ex = r.training_examples
  const decide = async (id: number, ok: boolean) => {
    await api.post(`/api/facts/${id}/${ok ? 'confirm' : 'reject'}`)
    onChange?.()
  }
  return (
    <article className="card space-y-3" aria-label={r.day}>
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 className="text-lg font-semibold">{t('growth.learned', { n: r.learned_count })}</h2>
        <span className="muted text-sm">{r.day}</span>
      </div>
      {r.new_facts.length > 0 && (
        <ul className="space-y-1 text-sm">
          {r.new_facts.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center gap-2">
              <span>
                {f.subject} <span className="muted">{f.relation.replace(/_/g, ' ')}</span> {f.object}
              </span>
              {onChange && f.status === 'suggested' && (
                <>
                  <button className="chip hover:bg-steel-950/5" onClick={() => decide(f.id, true)}>
                    ✓ {t('memory.confirm')}
                  </button>
                  <button className="chip hover:bg-steel-950/5" onClick={() => decide(f.id, false)}>
                    ✗ {t('memory.reject')}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
        <Stat
          label={r.twin_score ? t('twin.score') : t('growth.maturity')}
          value={`${r.twin_score ? (r.twin_score.score ?? '–') : (r.maturity?.score ?? '–')}/100`}
        />
        <Stat label={t('growth.streak')} value={`${r.streak_days} ${t('growth.days')}`} />
        <Stat label={t('growth.examples')} value={`+${ex.today} · ${ex.total}`} />
        <Stat label="Entries" value={String(r.entries_today)} />
      </div>
      <div>
        <div
          className="h-2 rounded bg-steel-950/10 overflow-hidden"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={ex.milestone}
          aria-valuenow={ex.total}
        >
          <div
            className="h-full bg-accent-400"
            style={{ width: `${Math.min(100, (ex.total / ex.milestone) * 100)}%` }}
          />
        </div>
        <p className="text-xs muted mt-1">{r.next_milestone}</p>
      </div>
      {r.insight && (
        <p className="text-sm">
          💡 <span className="muted">{t('growth.insight')}:</span> {r.insight}
        </p>
      )}
    </article>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-[var(--color-line)] p-2">
      <div className="text-xl font-semibold">{value}</div>
      <div className="text-xs muted">{label}</div>
    </div>
  )
}

export function Growth() {
  const { t } = useApp()
  const [reports, setReports] = useState<Report[]>([])
  const [busy, setBusy] = useState(false)
  const [last, setLast] = useState<Process | null>(null)
  const [error, setError] = useState('')
  const [twin, setTwin] = useState<TwinSummary | null>(null)
  const load = () => api.get<Report[]>('/api/daily/reports').then(setReports)
  useEffect(() => {
    load()
    api.get<TwinSummary>('/api/twin/summary').then(setTwin)
  }, [])

  async function process() {
    setBusy(true)
    setError('')
    try {
      setLast(await api.post<Process>('/api/daily/process'))
      await load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">{t('growth.title')}</h1>
        <button className="btn btn-primary ml-auto" onClick={process} disabled={busy}>
          {busy ? t('growth.processing') : '✨ ' + t('growth.process')}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}
      {last && (
        <details className="card text-sm" open>
          <summary className="font-medium cursor-pointer">{t('growth.steps')}</summary>
          <ul className="mt-2 space-y-1">
            {Object.entries(last.steps).map(([k, v]) => (
              <li key={k}>
                <strong>{k}</strong>:{' '}
                <span className="muted">
                  {Object.entries(v)
                    .filter(([, x]) => x !== null && !(Array.isArray(x) && !x.length))
                    .map(([a, b]) => `${a}=${typeof b === 'object' ? JSON.stringify(b) : b}`)
                    .join(', ')}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {reports.length === 0 ? (
        <EmptyState icon="🌱" title={t('growth.none')} />
      ) : (
        <ReportCard r={reports[0]} onChange={load} />
      )}
      {twin && (
        <section className="card space-y-2" aria-labelledby="twin-h">
          <div className="flex flex-wrap items-baseline gap-3">
            <h2 id="twin-h" className="font-semibold mr-auto">
              {t('twin.score')}: <span className="tabular-nums">{twin.score ?? '–'}</span>/100
            </h2>
            <a href="#/twin" className="btn text-sm">
              {twin.due ? t('twin.takeNow') : t('twin.open')}
            </a>
          </div>
          {twin.history.length > 0 ? (
            <TwinChart points={twin.history} />
          ) : (
            <p className="text-sm muted">{t('twin.first')}</p>
          )}
        </section>
      )}
      <WeeklyReview />
      {reports.length > 1 && (
        <section className="space-y-2">
          <h2 className="font-semibold">{t('growth.history')}</h2>
          {reports.slice(1).map((r) => (
            <ReportCard key={r.day} r={r} />
          ))}
        </section>
      )}
    </div>
  )
}
