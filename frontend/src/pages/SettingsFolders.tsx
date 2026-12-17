import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { useConfirm } from '../components/ui'

type Folder = {
  id: number
  path: string
  index_content: number
  include_guard: number
  preview: { files: number; capped: boolean }
}
type FoldersView = { folders: Folder[]; suggestions: string[]; ocr_available: boolean }

/** Phase 5: folders the twin may read (file index) and watch (guard). */
export function FoldersSettings() {
  const { t } = useApp()
  const confirm = useConfirm()
  const [view, setView] = useState<FoldersView | null>(null)
  const [path, setPath] = useState('')
  const [error, setError] = useState('')

  const load = () =>
    api
      .get<FoldersView>('/api/files/folders')
      .then(setView)
      .catch(() => setView({ folders: [], suggestions: [], ocr_available: false }))
  useEffect(() => {
    void load()
  }, [])

  async function add(p: string, e?: FormEvent) {
    e?.preventDefault()
    setError('')
    try {
      await api.post('/api/files/folders', { path: p })
      setPath('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  async function toggle(f: Folder, key: 'index_content' | 'include_guard') {
    await api.patch(`/api/files/folders/${f.id}`, { [key]: !f[key] })
    await load()
  }

  async function remove(f: Folder) {
    const ok = await confirm({
      title: t('folders.removeConfirm'),
      confirmLabel: t('folders.removeButton'),
      danger: true,
    })
    if (!ok) return
    await api.del(`/api/files/folders/${f.id}`)
    await load()
  }

  if (!view) return <p className="text-sm opacity-70">…</p>
  return (
    <div className="text-sm space-y-3">
      <p className="opacity-80">{t('folders.text')}</p>
      {view.folders.length === 0 && <p className="opacity-70">{t('folders.empty')}</p>}
      <ul className="space-y-2">
        {view.folders.map((f) => (
          <li key={f.id} className="rounded-lg border border-white/10 p-2">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono break-all">{f.path}</span>
              <button type="button" className="underline" onClick={() => void remove(f)}>
                {t('folders.remove')}
              </button>
            </div>
            <div className="opacity-70">
              {t('folders.count').replace('{n}', `${f.preview.files}${f.preview.capped ? '+' : ''}`)}
            </div>
            <label className="mr-4">
              <input type="checkbox" checked={!!f.index_content} onChange={() => void toggle(f, 'index_content')} />{' '}
              {t('folders.index')}
            </label>
            <label>
              <input type="checkbox" checked={!!f.include_guard} onChange={() => void toggle(f, 'include_guard')} />{' '}
              {t('folders.guard')}
            </label>
          </li>
        ))}
      </ul>
      {view.suggestions.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {view.suggestions.map((s) => (
            <button key={s} type="button" className="rounded-full border px-3 py-1" onClick={() => void add(s)}>
              + {s}
            </button>
          ))}
        </div>
      )}
      <form className="flex gap-2" onSubmit={(e) => void add(path, e)}>
        <input
          className="flex-1"
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder="~/Documents"
          aria-label={t('folders.add')}
        />
        <button type="submit" disabled={!path.trim()}>
          {t('folders.add')}
        </button>
      </form>
      {error && (
        <p role="alert" className="text-danger-400">
          {error}
        </p>
      )}
      <p className="opacity-70">{t('folders.never')}</p>
      {!view.ocr_available && <p className="opacity-70">{t('folders.noOcr')}</p>}
    </div>
  )
}
