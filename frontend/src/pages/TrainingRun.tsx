import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import type { CatalogueModel, RunsView, TrainingRun as Run } from '../lib/models'
import { LossChart } from '../components/LossChart'

type Target = 'local' | 'cpu'
const ADVANCED: { key: string; label: Key; step: number; def: number }[] = [
  { key: 'train.epochs', label: 'train.epochs', step: 1, def: 3 },
  { key: 'train.learning_rate', label: 'train.lr', step: 0.00001, def: 0.0002 },
  { key: 'lora.rank', label: 'train.rank', step: 4, def: 16 },
  { key: 'lora.alpha', label: 'train.alpha', step: 4, def: 32 },
  { key: 'train.max_seq_length', label: 'train.maxSeq', step: 256, def: 2048 },
]

const active = (r?: Run) => !!r && (r.status === 'running' || r.status === 'queued')
const eta = (s: number | null) =>
  s == null ? '' : s >= 3600 ? `${Math.round(s / 3600)} h` : `${Math.ceil(s / 60)} min`

/** Start a training run and follow it live (Phase 4 spec section 5). */
export function TrainingRun({ model }: { model: CatalogueModel | null }) {
  const { t } = useApp()
  const [view, setView] = useState<RunsView | null>(null)
  // The parent re-mounts this component (key) when the base model changes.
  const [target, setTarget] = useState<Target>(() =>
    model && !model.can_train_local && model.can_cpu_trial ? 'cpu' : 'local',
  )
  const [accept, setAccept] = useState(false)
  const [adv, setAdv] = useState<Record<string, number>>({})
  const [err, setErr] = useState('')

  const load = useCallback(() => api.get<RunsView>('/api/models/runs').then(setView), [])
  useEffect(() => {
    load()
  }, [load])
  const latest = view?.runs[0]
  useEffect(() => {
    if (!active(latest)) return
    const id = window.setInterval(load, 2000)
    return () => window.clearInterval(id)
  }, [latest, load])

  async function act(fn: () => Promise<unknown>) {
    setErr('')
    try {
      await fn()
      await load()
    } catch (e) {
      setErr((e as Error).message)
    }
  }

  const start = () =>
    act(() =>
      api.post('/api/models/train', {
        base_model: model?.id ?? '',
        target,
        accept_license: accept,
        overrides: Object.keys(adv).length ? adv : null,
      }),
    )

  if (!view) return null
  const canTarget = { local: !!model?.can_train_local, cpu: !!model?.can_cpu_trial }

  return (
    <section className="card space-y-3" aria-labelledby="train-h">
      <h2 id="train-h" className="font-semibold">
        {t('train.heading')}
      </h2>
      {!view.environment.installed && <p className="text-sm text-amber-800">{t('train.notInstalled')}</p>}

      {latest && (
        <div className="space-y-2 rounded-lg border border-[var(--color-line)] p-3" aria-live="polite">
          <p className="text-sm">
            <strong>{t(`train.status.${latest.status}` as Key)}</strong> · {latest.base_model} ·{' '}
            {t(`train.target.${latest.target}` as Key)}
            {latest.cpu_trial && <span className="chip ml-2">{t('train.cpuLabel')}</span>}
          </p>
          <progress className="w-full" value={latest.progress} max={1} aria-label={t('train.progress')} />
          <p className="text-sm muted">
            {Math.round(latest.progress * 100)}%
            {active(latest) && latest.eta_s != null && <> · {t('train.eta', { eta: eta(latest.eta_s) })}</>}
            {latest.message && <> · {latest.message}</>}
          </p>
          <LossChart points={latest.loss} label={t('train.lossChart')} />
          <div className="flex gap-2">
            {active(latest) && (
              <button className="btn" onClick={() => act(() => api.post(`/api/models/runs/${latest.id}/cancel`))}>
                {t('train.cancel')}
              </button>
            )}
            {(latest.status === 'failed' || latest.status === 'cancelled') && (
              <button className="btn" onClick={() => act(() => api.post(`/api/models/runs/${latest.id}/resume`))}>
                {t('train.resume')}
              </button>
            )}
          </div>
        </div>
      )}

      {!active(latest) && model && (
        <div className="space-y-2 text-sm">
          <fieldset className="space-y-1">
            <legend className="muted">{t('train.where')}</legend>
            {(['local', 'cpu'] as Target[]).map((tg) => (
              <label key={tg} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="target"
                  checked={target === tg}
                  disabled={!canTarget[tg]}
                  onChange={() => setTarget(tg)}
                />
                {t(`train.target.${tg}` as Key)}
                {!canTarget[tg] && (
                  <span className="muted">({tg === 'local' ? model.train_reason : t('train.cpuOnlyTiny')})</span>
                )}
              </label>
            ))}
            <label className="flex items-center gap-2 muted">
              <input type="radio" name="target" disabled />
              {t('train.target.rented')} ({t('train.soon')})
            </label>
          </fieldset>
          {target === 'cpu' && <p className="text-amber-800">{t('train.cpuWarning')}</p>}
          <details>
            <summary className="cursor-pointer">{t('train.advanced')}</summary>
            <div className="grid grid-cols-2 gap-2 mt-2 max-w-md">
              {ADVANCED.map((a) => (
                <label key={a.key} className="flex flex-col">
                  <span className="muted">{t(a.label)}</span>
                  <input
                    className="input"
                    type="number"
                    step={a.step}
                    value={adv[a.key] ?? a.def}
                    onChange={(e) => setAdv({ ...adv, [a.key]: Number(e.target.value) })}
                  />
                </label>
              ))}
            </div>
          </details>
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
            <span>{t('train.acceptLicense', { license: model.license })}</span>
          </label>
          <button className="btn btn-primary" disabled={!accept || !canTarget[target]} onClick={start}>
            {t('train.start', { model: model.name })}
          </button>
        </div>
      )}
      {err && <p className="text-sm text-red-700">{err}</p>}
    </section>
  )
}
