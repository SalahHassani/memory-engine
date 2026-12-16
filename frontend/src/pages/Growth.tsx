import { useEffect, useState } from 'react'
import { api, type Report } from '../lib/api'
import { useApp } from '../lib/app'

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
                  <button className="chip hover:bg-black/5" onClick={() => decide(f.id, true)}>
                    ✓ {t('memory.confirm')}
                  </button>
                  <button className="chip hover:bg-black/5" onClick={() => decide(f.id, false)}>
                    ✗ {t('memory.reject')}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
        <Stat label={t('growth.maturity')} value={`${r.maturity.score}/100`} />
        <Stat label={t('growth.streak')} value={`${r.streak_days} ${t('growth.days')}`} />
        <Stat label={t('growth.examples')} value={`+${ex.today} · ${ex.total}`} />
        <Stat label="Entries" value={String(r.entries_today)} />
      </div>
      <div>
        <div
          className="h-2 rounded bg-black/10 overflow-hidden"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={ex.milestone}
          aria-valuenow={ex.total}
        >
          <div
            className="h-full bg-indigo-400"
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

function Chart({ reports }: { reports: Report[] }) {
  const pts = [...reports].reverse()
  if (pts.length < 2) return null
  const w = 600,
    h = 120
  const x = (i: number) => (i / (pts.length - 1)) * (w - 20) + 10
  const y = (v: number) => h - 10 - (v / 100) * (h - 20)
  const d = pts.map((r, i) => `${i ? 'L' : 'M'}${x(i)},${y(r.maturity.score)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label="maturity chart">
      <path d={d} fill="none" stroke="#5b6ee1" strokeWidth="2.5" />
      {pts.map((r, i) => (
        <circle key={r.day} cx={x(i)} cy={y(r.maturity.score)} r="3" fill="#5b6ee1">
          <title>
            {r.day}: {r.maturity.score}
          </title>
        </circle>
      ))}
    </svg>
  )
}

export function Growth() {
  const { t } = useApp()
  const [reports, setReports] = useState<Report[]>([])
  const [busy, setBusy] = useState(false)
  const [last, setLast] = useState<Process | null>(null)
  const [error, setError] = useState('')
  const load = () => api.get<Report[]>('/api/daily/reports').then(setReports)
  useEffect(() => {
    load()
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
        <p role="alert" className="text-red-600 text-sm">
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
        <p className="muted">{t('growth.none')}</p>
      ) : (
        <ReportCard r={reports[0]} onChange={load} />
      )}
      {reports.length > 1 && (
        <section className="card">
          <h2 className="font-semibold mb-2">{t('growth.chart')}</h2>
          <Chart reports={reports} />
        </section>
      )}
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
