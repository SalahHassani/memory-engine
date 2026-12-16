import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Catalogue, CatalogueModel } from '../lib/models'

/** Base model choice (Phase 4 spec section 3): what this computer can run and train. */
export function ModelCatalogue({
  selected,
  onSelect,
}: {
  selected: string | null
  onSelect: (m: CatalogueModel) => void
}) {
  const { t } = useApp()
  const [c, setC] = useState<Catalogue | null>(null)

  useEffect(() => {
    api.get<Catalogue>('/api/models/catalogue').then((data) => {
      setC(data)
      const pick = data.models.find((m) => m.id === (selected ?? data.recommended))
      if (pick) onSelect(pick)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (!c) return null
  const hw = c.hardware
  const gpu = hw.gpus.length
    ? t('catalogue.gpu', { name: hw.gpus[0].name, vram: hw.best_vram_gb })
    : t('catalogue.noGpu')

  return (
    <section className="card space-y-3" aria-labelledby="cat-h">
      <h2 id="cat-h" className="font-semibold">
        {t('catalogue.heading')}
      </h2>
      <p className="text-sm muted">{t('catalogue.hardware', { gpu, ram: hw.ram_gb, cpus: hw.cpus })}</p>
      <ul className="space-y-2" role="radiogroup" aria-label={t('catalogue.heading')}>
        {c.models.map((m) => (
          <li key={m.id} className="rounded-lg border border-[var(--color-line)] p-2 text-sm">
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="base-model"
                className="mt-1"
                checked={selected === m.id}
                onChange={() => onSelect(m)}
              />
              <span className="flex-1 space-y-0.5">
                <span className="font-medium">{m.name}</span>{' '}
                {m.id === c.recommended && <span className="chip">{t('catalogue.recommended')}</span>}
                <span className="block">
                  <span title={m.run_reason}>
                    {m.can_run ? '✓' : '✗'} {t('catalogue.run')}
                  </span>
                  {' · '}
                  <span title={m.train_reason}>
                    {m.can_train_local ? '✓' : '✗'} {t('catalogue.trainHere')}
                  </span>
                  {m.can_cpu_trial && <> · {t('catalogue.cpuTrial')}</>}
                </span>
                <span className="block muted">
                  {m.license}
                  {m.gated && <> · {t('catalogue.gated')}</>} · {m.languages.slice(0, 4).join(', ')}
                </span>
                {m.notes && <span className="block muted">{m.notes}</span>}
                {selected === m.id && (
                  <span className="block mt-1">
                    <span className="block">{m.train_reason}</span>
                    <span className="block muted">
                      {t('catalogue.license')}: {m.license_note}{' '}
                      <a href={m.license_url} target="_blank" rel="noreferrer noopener" className="underline">
                        {t('catalogue.readLicense')}
                      </a>
                    </span>
                  </span>
                )}
              </span>
            </label>
          </li>
        ))}
      </ul>
    </section>
  )
}
