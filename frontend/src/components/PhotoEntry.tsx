import { useEffect, useState } from 'react'
import { api, type Entry } from '../lib/api'
import { useApp } from '../lib/app'

/** A photo entry in the Journal: the (metadata-free) photo, what the local vision model
 * saw, and the twin's one question with a field for my answer. */
export function PhotoEntry({ entry, onChange }: { entry: Entry; onChange: (e: Entry) => void }) {
  const { t } = useApp()
  const [src, setSrc] = useState<string | null>(null)
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const meta = entry.meta ?? {}

  useEffect(() => {
    if (!entry.media_id) return
    let url = ''
    api
      .blob(`/api/vault/${entry.media_id}`)
      .then((b) => {
        url = URL.createObjectURL(b)
        setSrc(url)
      })
      .catch(() => {})
    return () => {
      if (url) URL.revokeObjectURL(url)
    }
  }, [entry.media_id])

  async function send() {
    if (!answer.trim()) return
    setBusy(true)
    setError('')
    try {
      onChange(await api.post<Entry>(`/api/entries/${entry.id}/answer`, { text: answer }))
      setAnswer('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-2 space-y-2">
      {src && (
        <img
          src={src}
          alt={typeof meta.description === 'string' ? meta.description : t('photo.alt')}
          className="max-h-72 rounded-lg"
        />
      )}
      {typeof meta.description === 'string' && (
        <p className="text-xs muted">
          {t('photo.saw')} {meta.description}
        </p>
      )}
      {!meta.described && <p className="text-xs muted">{t('photo.looking')}</p>}
      {!!meta.described && !meta.answered && typeof meta.question === 'string' && (
        <div className="rounded-lg bg-accent-50 dark:bg-accent-950/40 p-3 space-y-2">
          <label htmlFor={`photo-answer-${entry.id}`} className="block text-sm font-medium">
            {meta.question}
          </label>
          <textarea
            id={`photo-answer-${entry.id}`}
            className="input min-h-16"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            maxLength={20000}
          />
          <button className="btn btn-primary text-sm" disabled={busy || !answer.trim()} onClick={send}>
            {t('photo.answer')}
          </button>
          {error && (
            <p role="alert" className="text-danger-text text-sm">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  )
}

/** A link/quote entry: what I pasted, shown as text (the app never opens or fetches it). */
export function LinkSource({ entry }: { entry: Entry }) {
  const meta = entry.meta ?? {}
  return (
    <div className="mt-2 border-l-2 border-accent-300 pl-3 text-sm space-y-1">
      {typeof meta.quote === 'string' && <p className="italic">“{meta.quote}”</p>}
      {typeof meta.url === 'string' && <p className="muted break-all text-xs">{meta.url}</p>}
    </div>
  )
}
