import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

type Sensitive = { tag_id: number; value: string; entry_id: number; created_at: string; text: string }
type Side = { id: number; created_at: string; kind: string; text: string }
type Pair = { a: Side; b: Side; similarity: number }

/** "This looks private, mark it?" and "Same thought twice, merge?" (Phase 4 spec 4).
 *  Nothing changes without my OK, and a merge can be undone. */
export function QualityCards({ onChange }: { onChange?: () => void }) {
  const { t } = useApp()
  const [sens, setSens] = useState<Sensitive[]>([])
  const [pairs, setPairs] = useState<Pair[]>([])
  const [undo, setUndo] = useState<number | null>(null)

  const load = useCallback(() => {
    api
      .get<{ items: Sensitive[] }>('/api/quality/sensitive')
      .then((r) => setSens(r.items ?? []))
      .catch(() => {})
    api
      .get<{ pairs: Pair[] }>('/api/quality/duplicates')
      .then((r) => setPairs(r.pairs ?? []))
      .catch(() => {})
  }, [])
  useEffect(load, [load])

  async function mark(s: Sensitive, ok: boolean) {
    await api.post(`/api/tags/${s.tag_id}/${ok ? 'confirm' : 'dismiss'}`).catch(() => {})
    setSens((l) => l.filter((x) => x.tag_id !== s.tag_id))
    onChange?.()
  }

  async function merge(p: Pair) {
    // Keep the older entry; the text keeps both versions when they differ.
    const [keep, remove] = p.a.id < p.b.id ? [p.a, p.b] : [p.b, p.a]
    const r = await api.post<{ merge_id: number }>('/api/quality/duplicates/merge', {
      keep_id: keep.id,
      remove_id: remove.id,
    })
    setUndo(r.merge_id)
    setPairs((l) => l.filter((x) => x !== p))
    onChange?.()
  }

  async function keepBoth(p: Pair) {
    await api.post('/api/quality/duplicates/dismiss', { a: p.a.id, b: p.b.id }).catch(() => {})
    setPairs((l) => l.filter((x) => x !== p))
  }

  async function undoMerge() {
    if (undo == null) return
    await api.post(`/api/quality/merges/${undo}/undo`).catch(() => {})
    setUndo(null)
    load()
    onChange?.()
  }

  const s = sens[0]
  const p = pairs[0]
  if (!s && !p && undo == null) return null
  return (
    <div className="space-y-3">
      {s && (
        <section className="card space-y-2" aria-labelledby="q-sens">
          <h2 id="q-sens" className="text-sm muted">
            🔐 {t(`quality.sens.${s.value}` as Key)}
          </h2>
          <p className="text-sm whitespace-pre-wrap">
            <span className="muted text-xs">{s.created_at.slice(0, 10)} · </span>
            {s.text}
          </p>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" onClick={() => mark(s, true)}>
              {t('quality.sensYes')}
            </button>
            <button className="btn" onClick={() => mark(s, false)}>
              {t('quality.sensNo')}
            </button>
            {sens.length > 1 && (
              <span className="text-xs muted self-center">{t('quality.more', { n: sens.length - 1 })}</span>
            )}
          </div>
        </section>
      )}
      {p && (
        <section className="card space-y-2" aria-labelledby="q-dup">
          <h2 id="q-dup" className="text-sm muted">
            👯 {t('quality.dupTitle')}
          </h2>
          <div className="grid sm:grid-cols-2 gap-2 text-sm">
            {[p.a, p.b].map((x) => (
              <blockquote key={x.id} className="border-l-4 border-[var(--color-line)] pl-3 whitespace-pre-wrap">
                <span className="muted text-xs block">{x.created_at.slice(0, 16).replace('T', ' ')}</span>
                {x.text}
              </blockquote>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" onClick={() => merge(p)}>
              {t('quality.merge')}
            </button>
            <button className="btn" onClick={() => keepBoth(p)}>
              {t('quality.keepBoth')}
            </button>
          </div>
        </section>
      )}
      {undo != null && (
        <p className="card text-sm flex items-center gap-2" role="status">
          {t('quality.merged')}
          <button className="underline" onClick={undoMerge}>
            {t('quality.undo')}
          </button>
        </p>
      )}
    </div>
  )
}
