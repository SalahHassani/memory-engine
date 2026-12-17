import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, type Fact } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { EmptyState, UndoBar } from '../components/ui'
import { useUndo } from '../components/ui/useUndo'
import { People } from './People'

const TOPICS = ['people', 'work', 'goals', 'habits', 'preferences', 'places', 'events', 'health', 'other']
type History = {
  id: number
  changed_at: string
  change: string
  old_value: string | null
  new_value: string | null
  note: string | null
}
type Style = {
  confidence: number
  words_seen: number
  languages?: Record<string, number>
  avg_sentence_words: number
  emoji_per_100_words: number
  top_emojis?: string[]
  formality: string
  favorite_words?: string[]
  favorite_phrases?: string[]
  openers?: string[]
  notes?: string
  never_use?: string[]
  favorite_phrases_user?: string[]
} | null

export function Memory() {
  const { t } = useApp()
  const [facts, setFacts] = useState<Fact[]>([])
  const [showOld, setShowOld] = useState(false)
  const [editing, setEditing] = useState<Fact | null>(null)
  const [open, setOpen] = useState<Record<number, 'history' | 'source' | null>>({})
  const [history, setHistory] = useState<Record<number, History[]>>({})
  const [style, setStyle] = useState<Style>(null)
  const [notes, setNotes] = useState('')
  const [neverUse, setNeverUse] = useState('')
  const [tab, setTab] = useState<'facts' | 'timeline' | 'people'>('facts')
  const [dups, setDups] = useState<{ keep: Fact; remove: Fact }[]>([])
  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const { items: undoItems, schedule, undo } = useUndo()
  const [nf, setNf] = useState({ subject: 'me', relation: '', object: '', topic: 'other', sensitivity: 'normal' })

  const load = useCallback(async () => {
    setFacts(await api.get<Fact[]>(`/api/facts?include_rejected=${showOld}`))
    api
      .get<{ pairs: { keep: Fact; remove: Fact }[] }>('/api/facts-duplicates')
      .then((r) => setDups(r.pairs ?? []))
      .catch(() => {})
  }, [showOld])

  function hide(id: number, on: boolean) {
    setHidden((h) => {
      const n = new Set(h)
      if (on) n.add(id)
      else n.delete(id)
      return n
    })
  }

  function removeFact(f: Fact) {
    hide(f.id, true)
    schedule(
      t('memory.deleted'),
      () => api.del(`/api/facts/${f.id}`),
      () => hide(f.id, false),
    )
  }

  async function mergePair(p: { keep: Fact; remove: Fact }) {
    const r = await api.post<{ keep_status: string; remove_status: string }>('/api/facts-merge', {
      keep_id: p.keep.id,
      remove_id: p.remove.id,
    })
    setDups((d) => d.filter((x) => x !== p))
    await load()
    // Already merged on the server; "undo" puts both facts back as they were.
    schedule(
      t('memory.merged'),
      () => Promise.resolve(),
      () =>
        api
          .post('/api/facts-merge/undo', {
            keep_id: p.keep.id,
            remove_id: p.remove.id,
            keep_status: r.keep_status,
            remove_status: r.remove_status,
          })
          .then(load),
    )
  }

  useEffect(() => {
    load()
  }, [load])
  useEffect(() => {
    api.get<Style>('/api/style').then((s) => {
      setStyle(s)
      setNotes(s?.notes ?? '')
      setNeverUse((s?.never_use ?? []).join(', '))
    })
  }, [])

  const act = async (p: Promise<unknown>) => {
    await p
    load()
  }

  async function toggle(f: Fact, what: 'history' | 'source') {
    const cur = open[f.id] === what ? null : what
    setOpen((o) => ({ ...o, [f.id]: cur }))
    if (cur === 'history') setHistory({ ...history, [f.id]: await api.get<History[]>(`/api/facts/${f.id}/history`) })
  }

  async function saveEdit(e: FormEvent) {
    e.preventDefault()
    if (!editing) return
    const { subject, relation, object, topic, sensitivity } = editing
    await api.patch(`/api/facts/${editing.id}`, { subject, relation, object, topic, sensitivity })
    setEditing(null)
    load()
  }

  async function addFact(e: FormEvent) {
    e.preventDefault()
    if (!nf.relation.trim() || !nf.object.trim()) return
    await api.post('/api/facts', nf)
    setNf({ ...nf, relation: '', object: '' })
    load()
  }

  async function saveStyle(e: FormEvent) {
    e.preventDefault()
    const s = await api.put<Style>('/api/style', {
      notes,
      never_use: neverUse
        .split(',')
        .map((x) => x.trim())
        .filter(Boolean),
      favorite_phrases_user: style?.favorite_phrases_user ?? [],
    })
    setStyle(s)
  }

  const visible = facts.filter(
    (f) => !hidden.has(f.id) && (showOld || (f.status !== 'outdated' && f.status !== 'rejected')),
  )
  const pending = visible.filter((f) => f.status === 'suggested')
  const grouped = TOPICS.map(
    (tp) => [tp, visible.filter((f) => f.topic === tp && f.status !== 'suggested')] as const,
  ).filter(([, l]) => l.length)

  const row = (f: Fact) => (
    <li key={f.id} className="card !p-3">
      {editing?.id === f.id ? (
        <form onSubmit={saveEdit} className="grid gap-2 sm:grid-cols-3">
          <input
            className="input"
            value={editing.subject}
            onChange={(e) => setEditing({ ...editing, subject: e.target.value })}
            aria-label={t('memory.subject')}
          />
          <input
            className="input"
            value={editing.relation}
            onChange={(e) => setEditing({ ...editing, relation: e.target.value })}
            aria-label={t('memory.relation')}
          />
          <input
            className="input"
            value={editing.object}
            onChange={(e) => setEditing({ ...editing, object: e.target.value })}
            aria-label={t('memory.object')}
          />
          <select
            className="input"
            value={editing.topic}
            onChange={(e) => setEditing({ ...editing, topic: e.target.value })}
          >
            {TOPICS.map((tp) => (
              <option key={tp} value={tp}>
                {t(`topic.${tp}` as Key)}
              </option>
            ))}
          </select>
          <select
            className="input"
            value={editing.sensitivity}
            onChange={(e) => setEditing({ ...editing, sensitivity: e.target.value })}
          >
            {['normal', 'private', 'secret'].map((s) => (
              <option key={s} value={s}>
                {t(`sens.${s}` as Key)}
              </option>
            ))}
          </select>
          <div className="flex gap-2">
            <button className="btn btn-primary">{t('memory.save')}</button>
            <button type="button" className="btn" onClick={() => setEditing(null)}>
              {t('memory.cancel')}
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className={f.status === 'outdated' || f.status === 'rejected' ? 'line-through muted' : ''}>
              <strong>{f.subject}</strong> <span className="muted">{f.relation.replace(/_/g, ' ')}</span>{' '}
              <strong>{f.object}</strong>
            </span>
            <span className="chip">{t(`status.${f.status}` as Key)}</span>
            {f.sensitivity !== 'normal' && <span className="chip">🔐 {t(`sens.${f.sensitivity}` as Key)}</span>}
            <span className="chip" title={t('memory.confidence')}>
              <span className="inline-block h-1.5 w-10 rounded bg-steel-950/10 overflow-hidden">
                <span className="block h-full bg-accent-400" style={{ width: `${f.confidence * 100}%` }} />
              </span>
              {Math.round(f.confidence * 100)}%
            </span>
            {f.valid_from && (
              <span className="text-xs muted">
                {f.valid_from}
                {f.valid_to ? ` → ${f.valid_to}` : ''}
              </span>
            )}
          </div>
          <div className="mt-2 flex flex-wrap gap-2 text-sm">
            {f.status !== 'confirmed' && (
              <button className="btn !py-1" onClick={() => act(api.post(`/api/facts/${f.id}/confirm`))}>
                ✓ {t('memory.confirm')}
              </button>
            )}
            {f.status !== 'rejected' && (
              <button className="btn !py-1" onClick={() => act(api.post(`/api/facts/${f.id}/reject`))}>
                ✗ {t('memory.reject')}
              </button>
            )}
            <button className="btn !py-1" onClick={() => setEditing(f)}>
              {t('memory.edit')}
            </button>
            <button className="btn !py-1" onClick={() => toggle(f, 'history')} aria-expanded={open[f.id] === 'history'}>
              {t('memory.history')}
            </button>
            {f.source && (
              <button className="btn !py-1" onClick={() => toggle(f, 'source')} aria-expanded={open[f.id] === 'source'}>
                {t('memory.source')}
              </button>
            )}
            <button className="btn !py-1 text-danger-text" onClick={() => removeFact(f)}>
              {t('memory.delete')}
            </button>
          </div>
          {open[f.id] === 'source' && f.source && (
            <blockquote className="mt-2 text-sm border-l-2 border-accent-300 pl-3 whitespace-pre-wrap">
              <span className="muted text-xs">{new Date(f.source.created_at).toLocaleString()}</span>
              <br />
              {f.source.text}
            </blockquote>
          )}
          {open[f.id] === 'history' && (
            <ol className="mt-2 text-xs space-y-1">
              {(history[f.id] ?? []).map((h) => (
                <li key={h.id}>
                  <span className="muted">{new Date(h.changed_at).toLocaleString()}</span> · {h.change}
                  {h.new_value && <code className="ml-1">{h.new_value}</code>}
                  {h.note && <em className="ml-1">({h.note})</em>}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </li>
  )

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <h1 className="text-2xl font-semibold">{t('memory.title')}</h1>
        <label className="ml-auto text-sm flex gap-2 items-center">
          <input type="checkbox" checked={showOld} onChange={(e) => setShowOld(e.target.checked)} />{' '}
          {t('memory.showOld')}
        </label>
      </div>
      <div className="flex gap-1" role="tablist" aria-label={t('memory.views')}>
        {(['facts', 'timeline', 'people'] as const).map((v) => (
          <button
            key={v}
            role="tab"
            aria-selected={tab === v}
            className={`btn text-sm ${tab === v ? 'btn-primary' : ''}`}
            onClick={() => setTab(v)}
          >
            {t(`memory.tab.${v}` as Key)}
          </button>
        ))}
      </div>
      {tab === 'people' && <People embedded />}
      {tab === 'timeline' && <FactTimeline facts={visible} />}
      {tab === 'facts' && facts.length === 0 && (
        <EmptyState icon="🧠" title={t('memory.empty')} hint={t('memory.emptyHint')} />
      )}
      {tab === 'facts' && dups.length > 0 && (
        <section className="card space-y-2" aria-labelledby="dup-title">
          <h2 id="dup-title" className="text-sm muted">
            👯 {t('memory.dupTitle')}
          </h2>
          <p>
            <strong>{dups[0].keep.object}</strong> · <strong>{dups[0].remove.object}</strong>{' '}
            <span className="muted text-sm">({dups[0].keep.relation.replace(/_/g, ' ')})</span>
          </p>
          <div className="flex gap-2">
            <button className="btn btn-primary" onClick={() => mergePair(dups[0])}>
              {t('memory.merge')}
            </button>
            <button className="btn" onClick={() => setDups((d) => d.slice(1))}>
              {t('quality.keepBoth')}
            </button>
          </div>
        </section>
      )}
      {tab === 'facts' && pending.length > 0 && (
        <section>
          <h2 className="font-semibold mb-2">
            {t('memory.toConfirm')} ({pending.length})
          </h2>
          <ul className="space-y-2">{pending.map(row)}</ul>
        </section>
      )}
      {tab === 'facts' && grouped.length > 0 && <h2 className="font-semibold">{t('memory.all')}</h2>}
      {(tab === 'facts' ? grouped : []).map(([tp, list]) => (
        <section key={tp}>
          <h3 className="text-sm font-semibold muted mb-2">{t(`topic.${tp}` as Key)}</h3>
          <ul className="space-y-2">{list.map(row)}</ul>
        </section>
      ))}

      {tab === 'facts' && (
        <form onSubmit={addFact} className="card space-y-2">
          <h2 className="font-semibold">{t('memory.add')}</h2>
          <div className="grid gap-2 sm:grid-cols-3">
            <input
              className="input"
              value={nf.subject}
              onChange={(e) => setNf({ ...nf, subject: e.target.value })}
              aria-label={t('memory.subject')}
            />
            <input
              className="input"
              placeholder="works_as / likes / lives_in"
              value={nf.relation}
              onChange={(e) => setNf({ ...nf, relation: e.target.value })}
              aria-label={t('memory.relation')}
            />
            <input
              className="input"
              placeholder="…"
              value={nf.object}
              onChange={(e) => setNf({ ...nf, object: e.target.value })}
              aria-label={t('memory.object')}
            />
            <select className="input" value={nf.topic} onChange={(e) => setNf({ ...nf, topic: e.target.value })}>
              {TOPICS.map((tp) => (
                <option key={tp} value={tp}>
                  {t(`topic.${tp}` as Key)}
                </option>
              ))}
            </select>
            <select
              className="input"
              value={nf.sensitivity}
              onChange={(e) => setNf({ ...nf, sensitivity: e.target.value })}
            >
              {['normal', 'private', 'secret'].map((s) => (
                <option key={s} value={s}>
                  {t(`sens.${s}` as Key)}
                </option>
              ))}
            </select>
            <button className="btn btn-primary">{t('memory.save')}</button>
          </div>
        </form>
      )}

      {tab === 'facts' && (
        <section className="card space-y-3">
          <h2 className="font-semibold">{t('memory.styleCard')}</h2>
          {!style?.confidence ? (
            <p className="muted text-sm">{t('memory.styleEmpty')}</p>
          ) : (
            <dl className="grid sm:grid-cols-2 gap-x-6 gap-y-1 text-sm">
              <dt className="muted">{t('style.confidence')}</dt>
              <dd>{t('style.confidenceValue', { pct: Math.round(style.confidence * 100), n: style.words_seen })}</dd>
              <dt className="muted">{t('style.languages')}</dt>
              <dd>
                {Object.entries(style.languages ?? {})
                  .map(([k, v]) => `${k} ${Math.round((v as number) * 100)}%`)
                  .join(', ') || '–'}
              </dd>
              <dt className="muted">{t('style.avgSentence')}</dt>
              <dd>{t('style.words', { n: style.avg_sentence_words })}</dd>
              <dt className="muted">{t('style.emoji')}</dt>
              <dd>
                {style.emoji_per_100_words} {(style.top_emojis ?? []).join(' ')}
              </dd>
              <dt className="muted">{t('style.formality')}</dt>
              <dd>{style.formality}</dd>
              <dt className="muted">{t('style.favWords')}</dt>
              <dd>{(style.favorite_words ?? []).join(', ') || '–'}</dd>
              <dt className="muted">{t('style.favPhrases')}</dt>
              <dd>{(style.favorite_phrases ?? []).join(', ') || '–'}</dd>
              <dt className="muted">{t('style.openers')}</dt>
              <dd>{(style.openers ?? []).join(', ') || '–'}</dd>
            </dl>
          )}
          <form onSubmit={saveStyle} className="space-y-2">
            <label className="block text-sm">
              {t('memory.notes')}
              <textarea className="input mt-1" value={notes} onChange={(e) => setNotes(e.target.value)} />
            </label>
            <label className="block text-sm">
              {t('memory.neverUse')}
              <input className="input mt-1" value={neverUse} onChange={(e) => setNeverUse(e.target.value)} />
            </label>
            <button className="btn">{t('memory.save')}</button>
          </form>
        </section>
      )}
      <UndoBar items={undoItems} undo={undo} />
    </div>
  )
}

/** What I told the twin, month by month (Phase 4 spec 6). */
function FactTimeline({ facts }: { facts: Fact[] }) {
  const { t, lang } = useApp()
  if (!facts.length) return <EmptyState icon="🗓" title={t('memory.empty')} />
  const sorted = [...facts].sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
  const months = sorted.reduce<Record<string, Fact[]>>((acc, f) => {
    const k = (f.created_at ?? '').slice(0, 7)
    ;(acc[k] ||= []).push(f)
    return acc
  }, {})
  return (
    <ol className="space-y-4 border-l-2 border-[var(--color-line)] pl-4">
      {Object.entries(months).map(([m, list]) => (
        <li key={m}>
          <h2 className="text-sm font-semibold muted">
            {m ? new Date(`${m}-01T12:00:00`).toLocaleDateString(lang, { month: 'long', year: 'numeric' }) : '–'}
          </h2>
          <ul className="mt-1 space-y-1 text-sm">
            {list.map((f) => (
              <li key={f.id} className={f.status === 'outdated' || f.status === 'rejected' ? 'line-through muted' : ''}>
                <span className="muted text-xs mr-2">
                  {new Date(f.created_at).toLocaleDateString(lang, { day: 'numeric', month: 'short' })}
                </span>
                {f.subject} {f.relation.replace(/_/g, ' ')} <strong>{f.object}</strong>
                <span className="chip ml-2">{t(`status.${f.status}` as Key)}</span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  )
}
