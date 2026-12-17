import { useState, type FormEvent } from 'react'
import { api, type Entry } from '../lib/api'
import { useApp } from '../lib/app'

/** Save a link or a quote plus what I think about it. Nothing is fetched. */
export function LinkForm({ onSaved, onCancel }: { onSaved: (e: Entry) => void; onCancel: () => void }) {
  const { t } = useApp()
  const [url, setUrl] = useState('')
  const [quote, setQuote] = useState('')
  const [thought, setThought] = useState('')
  const [error, setError] = useState('')

  async function save(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      onSaved(await api.post<Entry>('/api/entries/link', { url, quote, thought }))
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <form onSubmit={save} className="space-y-2 rounded-lg border border-[var(--color-line)] p-3">
      <p className="text-xs muted">{t('link.intro')}</p>
      <label className="block text-sm">
        {t('link.url')}
        <input className="input mt-1" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
      </label>
      <label className="block text-sm">
        {t('link.quote')}
        <textarea className="input mt-1 min-h-16" value={quote} onChange={(e) => setQuote(e.target.value)} />
      </label>
      <label className="block text-sm">
        {t('link.thought')}
        <textarea className="input mt-1 min-h-16" value={thought} onChange={(e) => setThought(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!thought.trim() || (!url.trim() && !quote.trim())}>
          {t('link.save')}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          {t('memory.cancel')}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}
    </form>
  )
}
