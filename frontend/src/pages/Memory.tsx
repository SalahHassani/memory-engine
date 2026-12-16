import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, type Fact } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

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
  const [nf, setNf] = useState({ subject: 'me', relation: '', object: '', topic: 'other', sensitivity: 'normal' })

  const load = useCallback(async () => {
    setFacts(await api.get<Fact[]>(`/api/facts?include_rejected=${showOld}`))
  }, [showOld])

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

  const visible = facts.filter((f) => showOld || (f.status !== 'outdated' && f.status !== 'rejected'))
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
            aria-label="subject"
          />
          <input
            className="input"
            value={editing.relation}
            onChange={(e) => setEditing({ ...editing, relation: e.target.value })}
            aria-label="relation"
          />
          <input
            className="input"
            value={editing.object}
            onChange={(e) => setEditing({ ...editing, object: e.target.value })}
            aria-label="object"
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
              <span className="inline-block h-1.5 w-10 rounded bg-black/10 overflow-hidden">
                <span className="block h-full bg-indigo-400" style={{ width: `${f.confidence * 100}%` }} />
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
            <button
              className="btn !py-1 text-red-600"
              onClick={() => window.confirm(t('memory.delete') + '?') && act(api.del(`/api/facts/${f.id}`))}
            >
              {t('memory.delete')}
            </button>
          </div>
          {open[f.id] === 'source' && f.source && (
            <blockquote className="mt-2 text-sm border-l-2 border-indigo-300 pl-3 whitespace-pre-wrap">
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
      {facts.length === 0 && <p className="muted">{t('memory.empty')}</p>}
      {pending.length > 0 && (
        <section>
          <h2 className="font-semibold mb-2">
            {t('memory.toConfirm')} ({pending.length})
          </h2>
          <ul className="space-y-2">{pending.map(row)}</ul>
        </section>
      )}
      {grouped.length > 0 && <h2 className="font-semibold">{t('memory.all')}</h2>}
      {grouped.map(([tp, list]) => (
        <section key={tp}>
          <h3 className="text-sm font-semibold muted mb-2">{t(`topic.${tp}` as Key)}</h3>
          <ul className="space-y-2">{list.map(row)}</ul>
        </section>
      ))}

      <form onSubmit={addFact} className="card space-y-2">
        <h2 className="font-semibold">{t('memory.add')}</h2>
        <div className="grid gap-2 sm:grid-cols-3">
          <input
            className="input"
            value={nf.subject}
            onChange={(e) => setNf({ ...nf, subject: e.target.value })}
            aria-label="subject"
          />
          <input
            className="input"
            placeholder="works_as / likes / lives_in"
            value={nf.relation}
            onChange={(e) => setNf({ ...nf, relation: e.target.value })}
            aria-label="relation"
          />
          <input
            className="input"
            placeholder="…"
            value={nf.object}
            onChange={(e) => setNf({ ...nf, object: e.target.value })}
            aria-label="object"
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

      <section className="card space-y-3">
        <h2 className="font-semibold">{t('memory.styleCard')}</h2>
        {!style?.confidence ? (
          <p className="muted text-sm">{t('memory.styleEmpty')}</p>
        ) : (
          <dl className="grid sm:grid-cols-2 gap-x-6 gap-y-1 text-sm">
            <dt className="muted">confidence</dt>
            <dd>
              {Math.round(style.confidence * 100)}% ({style.words_seen} words)
            </dd>
            <dt className="muted">languages</dt>
            <dd>
              {Object.entries(style.languages ?? {})
                .map(([k, v]) => `${k} ${Math.round((v as number) * 100)}%`)
                .join(', ') || '–'}
            </dd>
            <dt className="muted">avg sentence</dt>
            <dd>{style.avg_sentence_words} words</dd>
            <dt className="muted">emoji / 100 words</dt>
            <dd>
              {style.emoji_per_100_words} {(style.top_emojis ?? []).join(' ')}
            </dd>
            <dt className="muted">formality</dt>
            <dd>{style.formality}</dd>
            <dt className="muted">favorite words</dt>
            <dd>{(style.favorite_words ?? []).join(', ') || '–'}</dd>
            <dt className="muted">favorite phrases</dt>
            <dd>{(style.favorite_phrases ?? []).join(', ') || '–'}</dd>
            <dt className="muted">openers</dt>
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
    </div>
  )
}
