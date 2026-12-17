import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { EmptyState, UndoBar } from '../components/ui'
import { useUndo } from '../components/ui/useUndo'

type Media = {
  id: string
  kind: string
  mime: string | null
  sha256: string
  duration: number | null
  created_at: string
  entry_id: number | null
}

export function Vault() {
  const { t } = useApp()
  const [items, setItems] = useState<Media[]>([])
  const [urls, setUrls] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const { items: undoItems, schedule, undo } = useUndo()
  const load = () => api.get<Media[]>('/api/vault').then(setItems)
  useEffect(() => {
    load()
  }, [])
  useEffect(() => () => Object.values(urls).forEach(URL.revokeObjectURL), [urls])

  async function upload(f: File | undefined) {
    if (!f) return
    setError('')
    const fd = new FormData()
    fd.append('file', f, 'upload')
    try {
      await api.post('/api/vault', fd)
      load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function view(m: Media) {
    const b = await api.blob(`/api/vault/${m.id}`)
    setUrls((u) => ({ ...u, [m.id]: URL.createObjectURL(b) }))
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">{t('vault.title')}</h1>
      <p className="muted">{t('vault.intro')}</p>
      <label className="btn w-fit">
        ⬆ {t('vault.upload')}
        <input type="file" accept="video/*,image/*" className="sr-only" onChange={(e) => upload(e.target.files?.[0])} />
      </label>
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}
      {items.length === 0 && <EmptyState icon="🔐" title={t('vault.empty')} hint={t('vault.emptyHint')} />}
      <ul className="grid sm:grid-cols-2 gap-3">
        {items
          .filter((m) => !hidden.has(m.id))
          .map((m) => (
            <li key={m.id} className="card space-y-2">
              <div className="flex items-center gap-2 text-sm">
                <span>{m.kind === 'voice' ? '🎙️' : m.kind === 'video' ? '🎬' : '🖼️'}</span>
                <span>{new Date(m.created_at).toLocaleString()}</span>
                {m.duration ? <span className="muted">{Math.round(m.duration)}s</span> : null}
                <span className="ml-auto flex gap-2">
                  <button className="underline" onClick={() => view(m)}>
                    {t('vault.view')}
                  </button>
                  <button
                    className="underline text-danger-text"
                    onClick={() => {
                      const show = (on: boolean) =>
                        setHidden((h) => {
                          const n = new Set(h)
                          if (on) n.delete(m.id)
                          else n.add(m.id)
                          return n
                        })
                      show(false)
                      schedule(
                        t('vault.deleted'),
                        () => api.del(`/api/vault/${m.id}`),
                        () => show(true),
                      )
                    }}
                  >
                    {t('vault.delete')}
                  </button>
                </span>
              </div>
              <code className="text-[10px] muted break-all">sha256 {m.sha256.slice(0, 16)}… · 🔐 AES-256-GCM</code>
              {urls[m.id] &&
                (m.kind === 'image' ? (
                  <img
                    src={urls[m.id]}
                    alt={t('vault.imageAlt', { date: new Date(m.created_at).toLocaleString() })}
                    className="rounded-lg"
                  />
                ) : m.kind === 'video' ? (
                  <video src={urls[m.id]} controls className="rounded-lg w-full" />
                ) : (
                  <audio src={urls[m.id]} controls className="w-full" />
                ))}
            </li>
          ))}
      </ul>
      <UndoBar items={undoItems} undo={undo} />
    </div>
  )
}
