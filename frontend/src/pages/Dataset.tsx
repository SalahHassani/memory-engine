import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { api, ApiError } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { answer, question, TOPICS, TYPES, type Example, type Stats } from '../lib/dataset'
import { Versions } from './DatasetVersions'
import { EmptyState, ErrorNote, UndoBar } from '../components/ui'
import { useUndo } from '../components/ui/useUndo'

const pct = (q: number) => `${Math.round(q * 100)}%`
const isTyping = (el: EventTarget | null) =>
  el instanceof HTMLElement && /INPUT|TEXTAREA|SELECT/.test(el.tagName) && !el.hasAttribute('readonly')

export function Dataset() {
  const { t } = useApp()
  const [tab, setTab] = useState<'review' | 'browse' | 'versions'>('review')
  const [stats, setStats] = useState<Stats | null>(null)
  const [msg, setMsg] = useState('')

  const loadStats = useCallback(() => api.get<Stats>('/api/dataset/stats').then(setStats), [])
  useEffect(() => {
    loadStats()
  }, [loadStats])

  async function generate() {
    try {
      const r = await api.post<{ sources_waiting: number; generator: string }>('/api/dataset/generate')
      setMsg(t('dataset.generating', { n: r.sources_waiting, gen: r.generator }))
    } catch (e) {
      setMsg((e as Error).message)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold mr-auto">{t('dataset.title')}</h1>
        <button className="btn" onClick={generate}>
          {t('dataset.generate')}
        </button>
      </div>
      {msg && (
        <p className="text-sm muted" role="status">
          {msg}
        </p>
      )}
      {stats && <StatsBar s={stats} />}
      <div role="tablist" aria-label={t('dataset.title')} className="flex gap-1">
        {(['review', 'browse', 'versions'] as const).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            className={`btn ${tab === k ? 'btn-primary' : ''}`}
            onClick={() => setTab(k)}
          >
            {t(`dataset.tab.${k}` as Key)}
          </button>
        ))}
      </div>
      {tab === 'review' && <Review onChange={loadStats} />}
      {tab === 'browse' && <Browse onChange={loadStats} />}
      {tab === 'versions' && <Versions />}
    </div>
  )
}

export function StatsBar({ s }: { s: Stats }) {
  const { t } = useApp()
  const max = Math.max(1, ...s.topic_balance.map((x) => x.approved))
  const rows = [...s.topic_balance].sort((a, b) => b.approved - a.approved)
  const target = Math.min(s.reviewed_today, s.daily_target)
  return (
    <section className="card space-y-3" aria-label={t('dataset.stats')}>
      <div className="flex flex-wrap gap-4 text-sm">
        <span>
          <strong>{s.pending}</strong> {t('dataset.status.pending')}
        </span>
        <span>
          <strong>{s.approved}</strong> {t('dataset.status.approved')}
        </span>
        <span>
          <strong>{s.rejected}</strong> {t('dataset.status.rejected')}
        </span>
        <span className="ml-auto">
          {t('dataset.today', { n: s.reviewed_today, target: s.daily_target })}{' '}
          {s.reviewed_today >= s.daily_target ? '✓' : ''}
        </span>
      </div>
      <div className="grid sm:grid-cols-2 gap-3">
        <Meter
          label={t('dataset.progress', { n: s.approved, total: s.milestone })}
          value={s.approved}
          max={s.milestone}
        />
        <Meter label={t('dataset.dailyTarget', { n: s.daily_target })} value={target} max={s.daily_target} />
      </div>
      <details>
        <summary className="cursor-pointer text-sm">{t('dataset.topicBalance')}</summary>
        <ul className="mt-2 space-y-1 text-sm" aria-label={t('dataset.topicBalance')}>
          {rows.map((r) => (
            <li
              key={r.topic}
              className="grid grid-cols-[8rem_1fr_3rem] items-center gap-2"
              title={`${r.topic}: ${r.approved}`}
            >
              <span className="truncate">{r.topic.replace('_', ' ')}</span>
              <span className="h-3 rounded bg-steel-950/5 overflow-hidden">
                <span
                  className="block h-full rounded-r bg-accent-400"
                  style={{ width: `${(r.approved / max) * 100}%` }}
                />
              </span>
              <span className="text-right tabular-nums">{r.approved}</span>
            </li>
          ))}
        </ul>
      </details>
    </section>
  )
}

function Meter({ label, value, max }: { label: string; value: number; max: number }) {
  return (
    <div>
      <div
        className="h-2 rounded bg-steel-950/10 overflow-hidden"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={value}
      >
        <div className="h-full bg-accent-400" style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
      </div>
      <p className="text-xs muted mt-1">{label}</p>
    </div>
  )
}

function Chips({ e }: { e: Example }) {
  const { t } = useApp()
  return (
    <div className="flex flex-wrap gap-1 text-xs">
      <span className="chip" title={t('dataset.quality')}>
        {t('dataset.quality')} {pct(e.quality)}
      </span>
      <span className="chip">{t(`extype.${e.type}` as Key)}</span>
      <span className="chip">{t(`area.${e.topic}` as Key)}</span>
      <span className="chip">{e.language}</span>
      <span className="chip">{t(`gen.${e.generator}` as Key)}</span>
      {e.edited && <span className="chip">✎ {t('dataset.edited')}</span>}
      {e.origin_quality && <span className="chip">{t(`origin.${e.origin_quality}` as Key)}</span>}
      {!!e.gold && <span className="chip">⭐ {t('dataset.gold')}</span>}
    </div>
  )
}

export function Review({ onChange }: { onChange: () => void }) {
  const { t } = useApp()
  const reduce = useReducedMotion()
  const [queue, setQueue] = useState<Example[] | null>(null)
  const [editing, setEditing] = useState(false)
  const [q, setQ] = useState('')
  const [a, setA] = useState('')
  const [showSource, setShowSource] = useState(false)
  const [error, setError] = useState('')
  const [last, setLast] = useState<Example | null>(null)

  const load = useCallback(async () => {
    const r = await api.get<{ examples: Example[] }>('/api/dataset/examples?status=pending&order=smart&limit=200')
    setQueue(r.examples)
  }, [])
  useEffect(() => {
    load()
  }, [load])

  const card = queue?.[0]
  const sameSource = useMemo(
    () =>
      card?.source_entry_id
        ? (queue ?? []).filter((x) => x.source_entry_id === card.source_entry_id && x.quality >= 0.85)
        : [],
    [queue, card],
  )

  const next = useCallback(() => {
    setQueue((qs) => (qs ? qs.slice(1) : qs))
    setEditing(false)
    setShowSource(false)
    setError('')
  }, [])

  const act = useCallback(
    async (kind: 'approve' | 'reject' | 'skip') => {
      if (!card) return
      if (kind === 'skip') {
        setQueue((qs) => (qs ? [...qs.slice(1), qs[0]] : qs))
        setShowSource(false)
        return
      }
      try {
        await api.post(`/api/dataset/examples/${card.id}/${kind}`)
        setLast(card)
        next()
        onChange()
      } catch (e) {
        setError(e instanceof ApiError ? e.message : String(e))
      }
    },
    [card, next, onChange],
  )

  const startEdit = useCallback(() => {
    if (!card) return
    setQ(question(card))
    setA(answer(card))
    setEditing(true)
  }, [card])

  async function saveEdit() {
    if (!card) return
    try {
      await api.patch(`/api/dataset/examples/${card.id}`, { question: q, answer: a, approve: true })
      setLast(card)
      next()
      onChange()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function undo() {
    if (!last) return
    const r = await api.post<Example>(`/api/dataset/examples/${last.id}/reset`)
    setQueue((qs) => [{ ...last, ...r, source: last.source }, ...(qs ?? [])])
    setLast(null)
    onChange()
  }

  async function batch() {
    if (!card?.source_entry_id) return
    const r = await api.post<{ approved: number[] }>('/api/dataset/batch-approve', {
      source_entry_id: card.source_entry_id,
    })
    setQueue((qs) => (qs ?? []).filter((x) => !r.approved.includes(x.id)))
    onChange()
  }

  // Layout effect: the listener with the current card is attached in the same commit that
  // shows the card, so a key pressed right after the card appears is never lost.
  useLayoutEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target) || editing || e.metaKey || e.ctrlKey || e.altKey) {
        if (editing && e.key === 'Escape') setEditing(false)
        return
      }
      if (e.key === 'ArrowRight') act('approve')
      else if (e.key === 'ArrowLeft') act('reject')
      else if (e.key.toLowerCase() === 's') act('skip')
      else if (e.key.toLowerCase() === 'e') {
        e.preventDefault()
        startEdit()
      } else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [act, startEdit, editing])

  if (!queue) return <p className="muted">{t('common.loading')}</p>
  if (!card)
    return (
      <div className="space-y-2 text-center">
        <EmptyState
          icon="✅"
          title={t('dataset.emptyTitle')}
          hint={t('dataset.empty')}
          action={
            <a className="btn" href="#/practice">
              {t('today.sug.practice')}
            </a>
          }
        />
        {last && (
          <button className="btn" onClick={undo}>
            ↶ {t('dataset.undo')}
          </button>
        )}
      </div>
    )

  return (
    <section aria-label={t('dataset.tab.review')} className="space-y-3">
      <p className="text-sm muted">
        {t('dataset.left', { n: queue.length })} · {t('dataset.keys')}
      </p>
      <motion.article
        key={card.id}
        className="card space-y-3 touch-pan-y"
        drag={editing || reduce ? false : 'x'}
        dragConstraints={{ left: 0, right: 0 }}
        dragElastic={0.6}
        onDragEnd={(_, info) => {
          if (info.offset.x > 120) act('approve')
          else if (info.offset.x < -120) act('reject')
        }}
        initial={reduce ? false : { opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        aria-live="polite"
      >
        {card.batch && (
          <p className="text-xs muted">
            {t('dataset.batchOf', {
              area: t(`area.${card.topic}` as Key),
              type: t(`extype.${card.type}` as Key),
              n: (queue ?? []).filter((x) => x.batch === card.batch).length,
            })}
          </p>
        )}
        <Chips e={card} />
        {editing ? (
          <div className="space-y-2">
            <label className="block text-sm">
              {t('dataset.question')}
              <textarea className="input" rows={2} value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
            <label className="block text-sm">
              {t('dataset.answer')}
              <textarea className="input" rows={5} value={a} onChange={(e) => setA(e.target.value)} autoFocus />
            </label>
            <div className="flex gap-2">
              <button className="btn btn-primary" onClick={saveEdit}>
                {t('dataset.saveApprove')}
              </button>
              <button className="btn" onClick={() => setEditing(false)}>
                {t('dataset.cancel')}
              </button>
            </div>
          </div>
        ) : (
          <>
            <div>
              <h2 className="text-xs uppercase tracking-wide muted">{t('dataset.question')}</h2>
              <p className="text-lg">{question(card)}</p>
            </div>
            <div>
              <h2 className="text-xs uppercase tracking-wide muted">{t('dataset.myAnswer')}</h2>
              <p className="whitespace-pre-wrap">{answer(card)}</p>
            </div>
          </>
        )}
        {card.quality_detail.problems && card.quality_detail.problems.length > 0 && (
          <ul className="text-xs muted list-disc pl-5">
            {card.quality_detail.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
        {card.source && (
          <div className="text-sm">
            <button className="underline" aria-expanded={showSource} onClick={() => setShowSource((v) => !v)}>
              {t('dataset.source')} ({card.source.created_at.slice(0, 10)})
            </button>
            {showSource && (
              <blockquote className="mt-2 border-l-4 border-[var(--color-line)] pl-3 whitespace-pre-wrap">
                {card.source.text}
              </blockquote>
            )}
          </div>
        )}
        {error && (
          <p className="text-sm text-danger-text" role="alert">
            {error}
          </p>
        )}
      </motion.article>
      {!editing && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <button className="btn" onClick={() => act('reject')} aria-keyshortcuts="ArrowLeft">
            ← {t('dataset.reject')}
          </button>
          <button className="btn" onClick={() => act('skip')} aria-keyshortcuts="S">
            {t('dataset.skip')} (S)
          </button>
          <button className="btn" onClick={startEdit} aria-keyshortcuts="E">
            {t('dataset.edit')} (E)
          </button>
          <button className="btn btn-primary" onClick={() => act('approve')} aria-keyshortcuts="ArrowRight">
            {t('dataset.approve')} →
          </button>
        </div>
      )}
      <div className="flex flex-wrap gap-2 text-sm">
        {sameSource.length > 1 && (
          <button className="btn" onClick={batch}>
            {t('dataset.batch', { n: sameSource.length })}
          </button>
        )}
        {last && (
          <button className="btn" onClick={undo}>
            ↶ {t('dataset.undo')}
          </button>
        )}
      </div>
    </section>
  )
}

type Filters = {
  status: string
  type: string
  topic: string
  language: string
  generator: string
  min_quality: string
  max_quality: string
  day_from: string
  day_to: string
}

function Browse({ onChange }: { onChange: () => void }) {
  const { t } = useApp()
  const [f, setF] = useState<Filters>({
    status: 'rejected',
    type: '',
    topic: '',
    language: '',
    generator: '',
    min_quality: '',
    max_quality: '',
    day_from: '',
    day_to: '',
  })
  const [page, setPage] = useState<{ total: number; examples: Example[] } | null>(null)
  const [error, setError] = useState('')
  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const { items: undoItems, schedule, undo } = useUndo()

  const load = useCallback(async () => {
    const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== '')).toString()
    setPage(await api.get(`/api/dataset/examples?limit=200&${qs}`))
  }, [f])
  useEffect(() => {
    load()
  }, [load])

  const set = (k: keyof Filters) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }))
  const sel = (k: keyof Filters, opts: string[]) => (
    <label className="text-sm">
      {t(`dataset.f.${k}` as Key)}
      <select className="input" value={f[k]} onChange={set(k)}>
        <option value="">{t('dataset.all')}</option>
        {opts.map((o) => (
          <option key={o} value={o}>
            {k === 'type' ? t(`extype.${o}` as Key) : k === 'topic' ? t(`area.${o}` as Key) : o}
          </option>
        ))}
      </select>
    </label>
  )
  async function act(e: Example, kind: 'approve' | 'reject' | 'reset') {
    try {
      await api.post(`/api/dataset/examples/${e.id}/${kind}`)
      setError('')
    } catch (err) {
      setError((err as Error).message)
    }
    load()
    onChange()
  }
  function remove(e: Example) {
    const show = (on: boolean) =>
      setHidden((h) => {
        const n = new Set(h)
        if (on) n.delete(e.id)
        else n.add(e.id)
        return n
      })
    show(false)
    schedule(
      t('dataset.deleted'),
      () => api.del(`/api/dataset/examples/${e.id}`).then(onChange),
      () => show(true),
    )
  }

  return (
    <section className="space-y-3" aria-label={t('dataset.tab.browse')}>
      <form className="card grid grid-cols-2 sm:grid-cols-5 gap-2" onSubmit={(e) => e.preventDefault()}>
        {sel('status', ['pending', 'approved', 'rejected'])}
        {sel('type', TYPES)}
        {sel('topic', TOPICS)}
        {sel('language', ['de', 'en', 'ur', 'other'])}
        {sel('generator', ['local', 'claude'])}
        <label className="text-sm">
          {t('dataset.f.min_quality')}
          <input
            className="input"
            type="number"
            min={0}
            max={1}
            step={0.05}
            value={f.min_quality}
            onChange={set('min_quality')}
          />
        </label>
        <label className="text-sm">
          {t('dataset.f.max_quality')}
          <input
            className="input"
            type="number"
            min={0}
            max={1}
            step={0.05}
            value={f.max_quality}
            onChange={set('max_quality')}
          />
        </label>
        <label className="text-sm">
          {t('dataset.f.day_from')}
          <input className="input" type="date" value={f.day_from} onChange={set('day_from')} />
        </label>
        <label className="text-sm">
          {t('dataset.f.day_to')}
          <input className="input" type="date" value={f.day_to} onChange={set('day_to')} />
        </label>
      </form>
      {!page ? (
        <p className="muted">{t('common.loading')}</p>
      ) : (
        <>
          <ErrorNote error={error} />
          <p className="text-sm muted">{t('dataset.found', { n: page.total })}</p>
          {page.total === 0 && <EmptyState icon="🔎" title={t('dataset.noMatch')} hint={t('journal.noMatchHint')} />}
          <ul className="space-y-2">
            {page.examples
              .filter((e) => !hidden.has(e.id))
              .map((e) => (
                <li key={e.id} className="card space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="chip">{t(`dataset.status.${e.status}` as Key)}</span>
                    <Chips e={e} />
                  </div>
                  <p className="font-medium">{question(e)}</p>
                  <p className="whitespace-pre-wrap text-sm">{answer(e)}</p>
                  {e.reject_reason && <p className="text-xs muted">{e.reject_reason}</p>}
                  <div className="flex flex-wrap gap-2 text-sm">
                    {e.status !== 'approved' && (
                      <button className="btn" onClick={() => act(e, 'approve')}>
                        {t('dataset.approve')}
                      </button>
                    )}
                    {e.status !== 'rejected' && (
                      <button className="btn" onClick={() => act(e, 'reject')}>
                        {t('dataset.reject')}
                      </button>
                    )}
                    {e.status !== 'pending' && (
                      <button className="btn" onClick={() => act(e, 'reset')}>
                        {t('dataset.backToPending')}
                      </button>
                    )}
                    <button className="btn" onClick={() => remove(e)}>
                      {t('dataset.delete')}
                    </button>
                  </div>
                </li>
              ))}
          </ul>
        </>
      )}
      <UndoBar items={undoItems} undo={undo} />
    </section>
  )
}
