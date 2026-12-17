import { CalendarImport } from '../components/CalendarImport'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { ACCEPT, COUNT_KEYS, SOURCES, type ImportJob, type Preview, type Source } from '../lib/imports'

export function ImportPage() {
  const { t } = useApp()
  const [source, setSource] = useState<Source>('whatsapp')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [keep, setKeep] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [jobs, setJobs] = useState<ImportJob[]>([])
  const folder = useRef<HTMLInputElement>(null)

  const loadJobs = useCallback(() => api.get<ImportJob[]>('/api/import/jobs').then(setJobs), [])
  useEffect(() => {
    loadJobs()
  }, [loadJobs])
  useEffect(() => {
    folder.current?.setAttribute('webkitdirectory', '')
  }, [source])
  // Poll while an import is running.
  const active = jobs.some((j) => j.status === 'queued' || j.status === 'running')
  useEffect(() => {
    if (!active) return
    const id = window.setInterval(loadJobs, 1500)
    return () => window.clearInterval(id)
  }, [active, loadJobs])

  async function choose(list: FileList | null) {
    if (!list?.length) return
    setError('')
    setBusy(true)
    setPreview(null)
    const fd = new FormData()
    fd.append('source', source)
    for (const f of Array.from(list)) fd.append('files', f, f.webkitRelativePath || f.name)
    try {
      setPreview(await api.post<Preview>('/api/import/preview', fd))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function pickOwner(owner: string) {
    if (!preview) return
    setPreview(await api.get<Preview>(`/api/import/preview/${preview.token}?owner=${encodeURIComponent(owner)}`))
  }

  async function start() {
    if (!preview?.owner) return
    setBusy(true)
    try {
      await api.post(`/api/import/preview/${preview.token}/start`, { owner: preview.owner, keep_original: keep })
      setPreview(null)
      setKeep(false)
      await loadJobs()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function discard() {
    if (preview) await api.del(`/api/import/preview/${preview.token}`)
    setPreview(null)
  }

  async function cancel(id: number) {
    await api.post(`/api/import/jobs/${id}/cancel`)
    loadJobs()
  }

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold">{t('import.title')}</h1>
      <p className="muted text-sm max-w-2xl">{t('import.intro')}</p>

      <section className="card space-y-3" aria-labelledby="imp-src">
        <h2 id="imp-src" className="font-medium">
          {t('import.chooseSource')}
        </h2>
        <div role="radiogroup" aria-labelledby="imp-src" className="flex flex-wrap gap-2">
          {SOURCES.map((s) => (
            <button
              key={s}
              role="radio"
              aria-checked={source === s}
              className={`btn ${source === s ? 'btn-primary' : ''}`}
              onClick={() => {
                setSource(s)
                setPreview(null)
              }}
            >
              {t(`import.source.${s}` as Key)}
            </button>
          ))}
        </div>
        <p className="text-sm">{t(`import.how.${source}` as Key)}</p>
        <div className="flex flex-wrap gap-2 items-center">
          <label className="btn">
            {t('import.chooseFiles')}
            <input
              type="file"
              className="sr-only"
              multiple
              accept={ACCEPT[source]}
              disabled={busy}
              onChange={(e) => {
                choose(e.target.files)
                e.target.value = ''
              }}
            />
          </label>
          {source === 'notes' && (
            <label className="btn">
              {t('import.chooseFolder')}
              <input
                ref={folder}
                type="file"
                className="sr-only"
                multiple
                disabled={busy}
                onChange={(e) => {
                  choose(e.target.files)
                  e.target.value = ''
                }}
              />
            </label>
          )}
          {busy && <span className="text-sm muted">{t('import.reading')}</span>}
        </div>
        <p className="text-xs muted">{t('import.safety')}</p>
        {error && (
          <p role="alert" className="text-danger-text text-sm">
            {error}
          </p>
        )}
      </section>

      {preview && (
        <PreviewCard
          p={preview}
          keep={keep}
          setKeep={setKeep}
          onOwner={pickOwner}
          onStart={start}
          onDiscard={discard}
          busy={busy}
        />
      )}

      {jobs.length > 0 && (
        <section className="card space-y-3" aria-labelledby="imp-jobs">
          <h2 id="imp-jobs" className="font-medium">
            {t('import.history')}
          </h2>
          <ul className="space-y-3">
            {jobs.map((j) => (
              <li key={j.id} className="space-y-1">
                <div className="flex flex-wrap gap-2 items-baseline text-sm">
                  <span className="font-medium">{t(`import.source.${j.source}` as Key)}</span>
                  <span className="muted">{j.file_names.slice(0, 2).join(', ')}</span>
                  <span className="chip">{t(`import.status.${j.status}` as Key)}</span>
                  {j.status === 'done' && (
                    <span>
                      {t('import.created', { n: j.entries_created })}
                      {j.date_from && ` · ${j.date_from} – ${j.date_to}`}
                    </span>
                  )}
                  {j.original_media_id && <span className="muted">· {t('import.originalKept')}</span>}
                  {(j.status === 'queued' || j.status === 'running') && (
                    <button className="btn text-xs ml-auto" onClick={() => cancel(j.id)}>
                      {t('import.cancel')}
                    </button>
                  )}
                </div>
                {(j.status === 'queued' || j.status === 'running') && (
                  <div
                    className="h-1.5 rounded-full bg-steel-950/10 overflow-hidden"
                    role="progressbar"
                    aria-label={t('import.progress')}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.round(j.progress * 100)}
                  >
                    <div className="h-full bg-accent-500" style={{ width: `${Math.round(j.progress * 100)}%` }} />
                  </div>
                )}
                {j.error && <p className="text-sm text-danger-text">{j.error}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
      <CalendarImport />
    </div>
  )
}

export function PreviewCard({
  p,
  keep,
  setKeep,
  onOwner,
  onStart,
  onDiscard,
  busy,
}: {
  p: Preview
  keep: boolean
  setKeep: (v: boolean) => void
  onOwner: (key: string) => void
  onStart: () => void
  onDiscard: () => void
  busy: boolean
}) {
  const { t } = useApp()
  return (
    <section className="card space-y-4" aria-labelledby="imp-pv">
      <h2 id="imp-pv" className="font-medium">
        {t('import.preview')}
      </h2>
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
        <div>
          <dt className="muted">{t('import.messages')}</dt>
          <dd className="text-lg tabular-nums">{p.messages}</dd>
        </div>
        <div>
          <dt className="muted">{t('import.dateRange')}</dt>
          <dd>{p.date_from ? `${p.date_from} – ${p.date_to}` : '–'}</dd>
        </div>
        <div>
          <dt className="muted">{t('import.willKeep')}</dt>
          <dd className="text-lg tabular-nums">{p.kept}</dd>
        </div>
        <div>
          <dt className="muted">{t('import.files')}</dt>
          <dd>
            {p.files.read}
            {p.files.skipped > 0 && <span className="muted"> ({t('import.skipped', { n: p.files.skipped })})</span>}
          </dd>
        </div>
      </dl>

      {p.senders.length > 0 && (
        <fieldset className="space-y-1">
          <legend className="text-sm font-medium">{t('import.whichIsYou')}</legend>
          {p.senders.map((s) => (
            <label key={s.key} className="flex items-center gap-2 text-sm">
              <input type="radio" name="owner" checked={s.me} onChange={() => onOwner(s.key)} />
              {s.name} <span className="muted">({t('import.nMessages', { n: s.count })})</span>
            </label>
          ))}
          <p className="text-xs muted">{t('import.namesNotStored')}</p>
        </fieldset>
      )}

      {p.people.length > 0 && (
        <div className="text-sm">
          <span className="font-medium">{t('import.peopleAs')}</span>{' '}
          {p.people.map((r) => (
            <span key={r} className="chip mr-1">
              {r}
            </span>
          ))}
        </div>
      )}

      {p.owner && (
        <ul className="text-sm grid sm:grid-cols-2 gap-x-6 gap-y-1">
          {COUNT_KEYS.filter((k) => p.counts[k]).map((k) => (
            <li key={k} className="flex gap-2">
              <span className="mr-auto">{t(`import.count.${k}` as Key)}</span>
              <span className="tabular-nums">{p.counts[k]}</span>
            </li>
          ))}
        </ul>
      )}

      {p.sample.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-medium">{t('import.sample')}</h3>
          {p.sample.map((s, i) => (
            <div key={i} className="rounded-lg border border-[var(--color-line)] p-2 text-sm space-y-1">
              {s.context && <p className="muted">↳ {s.context}</p>}
              <p>{s.text}</p>
            </div>
          ))}
        </div>
      )}

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
        {t('import.keepOriginal')}
      </label>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={busy || !p.owner || p.kept === 0} onClick={onStart}>
          {t('import.start', { n: p.kept })}
        </button>
        <button className="btn" onClick={onDiscard}>
          {t('import.discard')}
        </button>
      </div>
    </section>
  )
}
