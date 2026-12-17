import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { DailyQuestion as DQ } from '../lib/collect'

/** One deep, easy question a day on Home (Phase 4 spec 3.4). Never repeats. */
export function DailyQuestion({ onAnswered }: { onAnswered?: () => void } = {}) {
  const { t } = useApp()
  const [q, setQ] = useState<DQ | null>(null)
  const [text, setText] = useState('')
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [follow, setFollow] = useState<string | null>(null)
  const [more, setMore] = useState('')

  useEffect(() => {
    api
      .get<{ question: DQ | null }>('/api/daily-question')
      .then((r) => setQ(r.question))
      .catch(() => {})
  }, [])

  if (!q || q.status === 'skipped' || (q.status === 'answered' && !saved)) return null

  async function submit(e?: FormEvent) {
    e?.preventDefault()
    if (!q || !text.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      const r = await api.post<{ follow_up?: string | null }>(`/api/daily-question/${q.id}/answer`, { text })
      setFollow(r?.follow_up ?? null)
      setSaved(true)
      onAnswered?.()
      setText('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function skip() {
    if (!q) return
    await api.post(`/api/daily-question/${q.id}/skip`).catch(() => {})
    setQ({ ...q, status: 'skipped' })
  }

  return (
    <section className="card space-y-2" aria-labelledby="dq-title">
      <h2 id="dq-title" className="text-sm muted">
        ✨ {t('dq.title')} · {q.area_label}
      </h2>
      <p id="dq-text" className="text-lg font-medium">
        {q.text}
      </p>
      {saved && follow ? (
        <form
          className="space-y-2"
          onSubmit={async (e) => {
            e.preventDefault()
            if (!more.trim()) return
            await api.post(`/api/daily-question/${q.id}/more`, { text: more }).catch(() => {})
            setFollow(null)
          }}
        >
          <p id="dq-follow">{follow}</p>
          <textarea
            className="input w-full"
            rows={2}
            aria-labelledby="dq-follow"
            value={more}
            onChange={(e) => setMore(e.target.value)}
          />
          <div className="flex gap-2">
            <button className="btn btn-primary" disabled={!more.trim()}>
              {t('dq.more')}
            </button>
            <button type="button" className="btn" onClick={() => setFollow(null)}>
              {t('dq.skip')}
            </button>
          </div>
        </form>
      ) : saved ? (
        <p role="status" className="text-sm">
          {t('dq.saved')}
        </p>
      ) : (
        <form onSubmit={submit} className="space-y-2">
          <textarea
            id="dq-answer"
            aria-labelledby="dq-text"
            className="input w-full"
            rows={2}
            value={text}
            placeholder={t('dq.placeholder')}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit()
            }}
          />
          {error && (
            <p role="alert" className="text-sm text-danger-text">
              {error}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-primary" disabled={!text.trim() || busy}>
              {t('dq.save')}
            </button>
            <button type="button" className="btn" onClick={skip}>
              {t('dq.skip')}
            </button>
            <span className="text-xs muted">{t('dq.hint')}</span>
          </div>
        </form>
      )}
    </section>
  )
}
