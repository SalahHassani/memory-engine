import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { EmptyState } from '../components/ui'

export type Manifest = {
  version: string
  created_at: string
  files: Record<string, number>
  counts: {
    approved_examples: number
    train_examples: number
    eval_examples: number
    edited: number
    by_type: Record<string, number>
    by_topic: Record<string, number>
    by_language: Record<string, number>
    by_source: Record<string, number>
  }
  generator_mix: Record<string, number>
  date_range: { from: string; to: string }
  sha256: string
  note: string | null
}

export type Snapshot = { id: number; version: string; created_at: string; manifest: Manifest }
type ExportResult = { version: string; path: string; encrypted: boolean }

const mix = (o: Record<string, number>) =>
  Object.entries(o)
    .map(([k, v]) => `${k} ${v}`)
    .join(' · ')

/** "Freeze dataset" + list of frozen versions + export (Phase 2 spec section 7). */
export function Versions() {
  const { t } = useApp()
  const [list, setList] = useState<Snapshot[]>([])
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState('')
  const [exporting, setExporting] = useState<Snapshot | null>(null)

  const load = useCallback(() => api.get<Snapshot[]>('/api/dataset/snapshots').then(setList), [])
  useEffect(() => {
    load()
  }, [load])

  async function freeze() {
    try {
      const s = await api.post<Snapshot>('/api/dataset/snapshots', { note: note || null })
      setMsg(t('versions.frozen', { v: s.version }))
      setNote('')
      load()
    } catch (e) {
      setMsg((e as Error).message)
    }
  }

  return (
    <div className="space-y-4">
      <section className="card space-y-2">
        <h2 className="font-semibold">{t('versions.freezeTitle')}</h2>
        <p className="text-sm muted">{t('versions.freezeHelp')}</p>
        <div className="flex flex-wrap gap-2">
          <input
            className="input flex-1"
            maxLength={200}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t('versions.notePlaceholder')}
            aria-label={t('versions.note')}
          />
          <button className="btn btn-primary" onClick={freeze}>
            {t('versions.freeze')}
          </button>
        </div>
        {msg && (
          <p className="text-sm" role="status">
            {msg}
          </p>
        )}
      </section>

      {list.length === 0 ? (
        <EmptyState icon="🧊" title={t('versions.empty')} hint={t('versions.emptyHint')} />
      ) : (
        <ul className="space-y-3" aria-label={t('versions.list')}>
          {list.map((s) => (
            <li key={s.id} className="card space-y-1 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="font-mono">{s.version}</strong>
                <span className="muted">{new Date(s.created_at).toLocaleString()}</span>
                <button className="btn ml-auto" onClick={() => setExporting(s)}>
                  {t('versions.export')}
                </button>
              </div>
              {s.manifest.note && <p>{s.manifest.note}</p>}
              <p>
                {t('versions.counts', {
                  train: s.manifest.counts.train_examples,
                  eval: s.manifest.counts.eval_examples,
                  edited: s.manifest.counts.edited,
                })}
              </p>
              <p className="muted">
                {t('versions.range', { from: s.manifest.date_range.from, to: s.manifest.date_range.to })} ·{' '}
                {t('versions.generators')}: {mix(s.manifest.generator_mix)} · {mix(s.manifest.counts.by_language)}
              </p>
              <p className="muted">{mix(s.manifest.counts.by_topic)}</p>
              <p className="muted font-mono text-xs" title="sha256">
                {s.manifest.sha256.slice(0, 16)}…
              </p>
            </li>
          ))}
        </ul>
      )}
      {exporting && <ExportDialog snapshot={exporting} onClose={() => setExporting(null)} />}
    </div>
  )
}

export function ExportDialog({ snapshot, onClose }: { snapshot: Snapshot; onClose: () => void }) {
  const { t } = useApp()
  const [encrypted, setEncrypted] = useState(true)
  const [passphrase, setPassphrase] = useState('')
  const [confirmPlain, setConfirmPlain] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState<ExportResult | null>(null)

  const ready = encrypted ? passphrase.length > 0 : confirmPlain

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setDone(
        await api.post<ExportResult>(`/api/dataset/snapshots/${snapshot.id}/export`, {
          encrypted,
          passphrase: encrypted ? passphrase : null,
          confirm_plain: !encrypted && confirmPlain,
        }),
      )
      setPassphrase('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="export-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-steel-950/40 p-4"
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <form onSubmit={submit} className="card w-full max-w-md space-y-3">
        <h2 id="export-title" className="font-semibold">
          {t('versions.exportTitle', { v: snapshot.version })}
        </h2>
        {done ? (
          <>
            <p role="status">{t(done.encrypted ? 'versions.doneEncrypted' : 'versions.donePlain')}</p>
            <p className="font-mono text-xs break-all">{done.path}</p>
            {done.encrypted && <p className="text-sm muted">{t('versions.openHint')}</p>}
            <button type="button" className="btn btn-primary" onClick={onClose} autoFocus>
              {t('versions.close')}
            </button>
          </>
        ) : (
          <>
            <p className="text-sm muted">{t('versions.exportHelp')}</p>
            <fieldset className="space-y-1">
              <legend className="sr-only">{t('versions.format')}</legend>
              <label className="flex items-center gap-2">
                <input type="radio" checked={encrypted} onChange={() => setEncrypted(true)} />
                {t('versions.encrypted')}
              </label>
              <label className="flex items-center gap-2">
                <input type="radio" checked={!encrypted} onChange={() => setEncrypted(false)} />
                {t('versions.plain')}
              </label>
            </fieldset>
            {encrypted ? (
              <label className="block text-sm">
                {t('versions.passphrase')}
                <input
                  className="input mt-1"
                  type="password"
                  autoComplete="current-password"
                  value={passphrase}
                  onChange={(e) => setPassphrase(e.target.value)}
                  autoFocus
                />
              </label>
            ) : (
              <div className="rounded-lg border border-warn-500/60 bg-warn-500/10 p-3 text-sm space-y-2">
                <p>{t('versions.plainWarning')}</p>
                <label className="flex items-start gap-2">
                  <input type="checkbox" checked={confirmPlain} onChange={(e) => setConfirmPlain(e.target.checked)} />
                  {t('versions.confirmPlain')}
                </label>
              </div>
            )}
            {error && (
              <p role="alert" className="text-sm text-danger-600 dark:text-danger-400">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={onClose}>
                {t('dataset.cancel')}
              </button>
              <button className="btn btn-primary" disabled={!ready || busy}>
                {t('versions.doExport')}
              </button>
            </div>
          </>
        )}
      </form>
    </div>
  )
}
