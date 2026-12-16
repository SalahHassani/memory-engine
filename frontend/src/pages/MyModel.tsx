import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { allKeys, type Key } from '../lib/i18n'
import { ModelCatalogue } from '../components/ModelCatalogue'
import type { CatalogueModel, Level, Readiness, ReadinessCheck } from '../lib/models'
import { TrainingRun } from './TrainingRun'

const DOT: Record<Level, string> = { green: '🟢', amber: '🟡', red: '🔴' }
const TONE: Record<Level, string> = {
  green: 'border-green-500 bg-green-50 dark:bg-green-950',
  amber: 'border-amber-500 bg-amber-50 dark:bg-amber-950',
  red: 'border-red-500 bg-red-50 dark:bg-red-950',
}

const mix = (o: Record<string, number>) =>
  Object.entries(o)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `${k} ${v}`)
    .join(' · ')

const minutes = (m: number) => (m >= 90 ? `${Math.round(m / 60)} h` : `${m} min`)

/** "My Model" page (Phase 4). Step 2: is my dataset ready for training, and why (not)? */
export function MyModel() {
  const { t } = useApp()
  const [r, setR] = useState<Readiness | null>(null)
  const [err, setErr] = useState('')
  const [base, setBase] = useState<CatalogueModel | null>(null)

  const load = useCallback(
    () =>
      api
        .get<Readiness>('/api/models/readiness')
        .then(setR)
        .catch((e) => setErr((e as Error).message)),
    [],
  )
  useEffect(() => {
    load()
  }, [load])

  // Show the check in the UI language when there is a translation, else the server's English text.
  const tr = (key: string, fallback: string, vars: Record<string, string | number>) => {
    const k = `ready.${key}` as Key
    return allKeys.includes(k) ? t(k, vars) : fallback
  }
  const checkText = (c: ReadinessCheck) =>
    tr(c.key, c.text, {
      n: c.n ?? 0,
      topic: c.topic ?? '',
      share: c.share ?? 0,
      langs: (c.weak ?? []).join(', '),
      excluded: c.excluded ?? 0,
      ids: (c.ids ?? [])
        .slice(0, 10)
        .map((i) => `#${i}`)
        .join(', '),
    })

  async function toggleClaude(on: boolean) {
    await api.patch('/api/settings', { train_include_claude_examples: on })
    load()
  }

  if (err) return <p className="text-red-700">{err}</p>
  if (!r) return <p className="muted">{t('common.loading')}</p>
  const v = r.verdict

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">{t('model.heading')}</h1>
      <p className="muted text-sm">{t('model.intro')}</p>

      <section className={`card border-l-4 ${TONE[v.level]}`} aria-live="polite">
        <p className="text-2xl font-semibold" data-testid="verdict">
          {tr(`verdict.${v.key}`, v.text, { days: v.days ?? 0, n: v.n ?? 0 })}
        </p>
        <p className="text-sm muted">
          {t('model.counts', { train: r.counts.train, eval: r.counts.eval, pace: r.pace_per_day })}
        </p>
      </section>

      <section className="card space-y-2" aria-labelledby="checks-h">
        <h2 id="checks-h" className="font-semibold">
          {t('model.checks')}
        </h2>
        <ul className="space-y-1.5">
          {r.checks.map((c) => (
            <li key={c.id} className="flex gap-2 text-sm">
              <span aria-label={t(`model.level.${c.status}` as Key)}>{DOT[c.status]}</span>
              <span>{checkText(c)}</span>
            </li>
          ))}
        </ul>
        <label className="flex items-start gap-2 text-sm pt-2 border-t border-[var(--color-line)]">
          <input
            type="checkbox"
            className="mt-1"
            checked={r.include_claude}
            onChange={(e) => toggleClaude(e.target.checked)}
          />
          <span>
            {t('model.includeClaude')}
            <span className="block muted">{t('model.claudeTerms')}</span>
          </span>
        </label>
      </section>

      <section className="card space-y-1 text-sm" aria-labelledby="mix-h">
        <h2 id="mix-h" className="font-semibold">
          {t('model.mix')}
        </h2>
        <p>
          <span className="muted">{t('model.byTopic')}:</span> {mix(r.counts.by_topic) || '–'}
        </p>
        <p>
          <span className="muted">{t('model.byType')}:</span> {mix(r.counts.by_type) || '–'}
        </p>
        <p>
          <span className="muted">{t('model.byLanguage')}:</span> {mix(r.counts.by_language) || '–'}
        </p>
      </section>

      <ModelCatalogue selected={base?.id ?? null} onSelect={setBase} />

      <TrainingRun key={base?.id ?? 'none'} model={base} />

      <section className="card text-sm" aria-labelledby="est-h">
        <h2 id="est-h" className="font-semibold mb-2">
          {t('model.estimate')}
        </h2>
        <table className="w-full">
          <thead>
            <tr className="text-left muted">
              <th className="font-normal">{t('model.target')}</th>
              <th className="font-normal">{t('model.time')}</th>
              <th className="font-normal">{t('model.cost')}</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{t('model.target.local')}</td>
              <td>~{minutes(r.estimate.local_gpu.minutes)}</td>
              <td>{t('model.free')}</td>
            </tr>
            <tr>
              <td>{t('model.target.rented')}</td>
              <td>~{minutes(r.estimate.rented_gpu.minutes)}</td>
              <td>~€{r.estimate.rented_gpu.cost_eur.toFixed(2)}</td>
            </tr>
            <tr>
              <td>{t('model.target.cpu')}</td>
              <td>
                {r.estimate.cpu_trial.minutes[0]}–{r.estimate.cpu_trial.minutes[1]} min
              </td>
              <td>{t('model.free')}</td>
            </tr>
          </tbody>
        </table>
        <p className="muted mt-2">{t('model.estimateNote')}</p>
      </section>
    </div>
  )
}
