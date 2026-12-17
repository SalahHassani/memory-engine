import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { PracticeItem, PracticeToday } from '../lib/collect'

const ICON: Record<PracticeItem['channel'], string> = {
  email: '✉️',
  whatsapp: '💬',
  linkedin: '💼',
  sms: '📱',
  letter: '📝',
}

/** Writing Practice (Phase 4 spec 3.3): 3 real-life messages a day, answered in my own words. */
export function Practice() {
  const { t } = useApp()
  const [data, setData] = useState<PracticeToday | null>(null)
  const [error, setError] = useState('')

  const load = () =>
    api
      .get<PracticeToday>('/api/practice/today')
      .then(setData)
      .catch((e) => setError((e as Error).message))
  useEffect(() => {
    load()
  }, [])

  const open = data?.items.filter((i) => i.status === 'open') ?? []
  const done = data ? data.items.length - open.length : 0

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-xl font-semibold">✍️ {t('pr.title')}</h1>
        <p className="text-sm muted">{t('pr.intro')}</p>
      </header>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      {data && (
        <p className="text-sm muted" aria-live="polite">
          {t('pr.progress', { done, total: data.items.length })} ·{' '}
          {t('pr.stats', { n: data.stats.answered, words: data.stats.words })}
        </p>
      )}
      {data && data.items.length === 0 && <p className="card muted">{t('pr.empty')}</p>}
      {data && data.items.length > 0 && open.length === 0 && (
        <p className="card" role="status">
          🎉 {t('pr.allDone')}
        </p>
      )}
      {data?.items.map((it) => (
        <Scenario key={it.id} item={it} onDone={load} />
      ))}
    </div>
  )
}

function Scenario({ item, onDone }: { item: PracticeItem; onDone: () => void }) {
  const { t } = useApp()
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const id = `pr-msg-${item.id}`

  async function send() {
    if (!reply.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      await api.post(`/api/practice/${item.id}/reply`, { reply })
      onDone()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={`card space-y-3 ${item.status !== 'open' ? 'opacity-70' : ''}`}>
      <p className="text-sm muted">
        {ICON[item.channel]} {item.channel_label} · {item.sender}
      </p>
      <p id={id} className="whitespace-pre-wrap rounded-xl bg-[var(--color-mist)] p-3">
        {item.message}
      </p>
      {item.status === 'answered' && (
        <p className="whitespace-pre-wrap border-l-4 border-accent-400 pl-3">{item.reply}</p>
      )}
      {item.status === 'skipped' && <p className="text-sm muted">{t('pr.skipped')}</p>}
      {item.status === 'open' && (
        <>
          <label className="block text-sm">
            <span className="muted">{t('pr.yourReply')}</span>
            <textarea
              className="input w-full mt-1"
              rows={4}
              aria-describedby={id}
              value={reply}
              onChange={(e) => setReply(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send()
              }}
            />
          </label>
          {error && (
            <p role="alert" className="text-sm text-danger-text">
              {error}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-primary" disabled={!reply.trim() || busy} onClick={send}>
              {t('pr.send')}
            </button>
            <button
              className="btn"
              onClick={() =>
                api
                  .post(`/api/practice/${item.id}/skip`)
                  .then(onDone)
                  .catch(() => {})
              }
            >
              {t('pr.skip')}
            </button>
            <span className="text-xs muted">{t('dq.hint')}</span>
          </div>
        </>
      )}
    </section>
  )
}
