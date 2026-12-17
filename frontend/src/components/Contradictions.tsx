import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Contradiction } from '../lib/collect'

type Outcome = 'changed' | 'old_true' | 'both' | 'dismissed'

/** "In March you said X, now Y. Did something change?" (Phase 4 spec 3.5). One at a time. */
export function Contradictions() {
  const { t } = useApp()
  const [items, setItems] = useState<Contradiction[]>([])
  const [text, setText] = useState('')
  const [thanks, setThanks] = useState(false)

  useEffect(() => {
    api
      .get<{ items: Contradiction[] }>('/api/contradictions')
      .then((r) => setItems(r.items ?? []))
      .catch(() => {})
  }, [])

  const c = items[0]
  if (!c)
    return thanks ? (
      <p className="card text-sm" role="status">
        {t('cx.thanks')}
      </p>
    ) : null

  async function resolve(outcome: Outcome) {
    await api.post(`/api/contradictions/${c.id}`, { outcome, answer: text.trim() || null }).catch(() => {})
    setText('')
    setItems((l) => l.slice(1))
    setThanks(outcome !== 'dismissed')
  }

  return (
    <section className="card space-y-3" aria-labelledby="cx-title">
      <h2 id="cx-title" className="text-sm muted">
        🤔 {t('cx.title')}
      </h2>
      <p id="cx-q" className="font-medium">
        {c.question}
      </p>
      <textarea
        className="input w-full"
        rows={2}
        aria-labelledby="cx-q"
        placeholder={t('cx.placeholder')}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" onClick={() => resolve('changed')}>
          {t('cx.changed')}
        </button>
        <button className="btn" onClick={() => resolve('old_true')}>
          {t('cx.oldTrue')}
        </button>
        <button className="btn" onClick={() => resolve('both')}>
          {t('cx.both')}
        </button>
        <button className="btn" onClick={() => resolve('dismissed')}>
          {t('cx.dismiss')}
        </button>
      </div>
    </section>
  )
}
