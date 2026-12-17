import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { keyToAnswer, type CardAnswer, type OpinionCard, type Profile, type ProfileItem } from '../lib/collect'

const ROUND_SECONDS = 120

/** Opinion Cards (Phase 4 spec 3.2): fast "this or that" + the editable values profile. */
export function Opinions() {
  const { t } = useApp()
  const [tab, setTab] = useState<'play' | 'profile'>('play')
  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-xl font-semibold">🃏 {t('op.title')}</h1>
        <p className="text-sm muted">{t('op.intro')}</p>
      </header>
      <div role="tablist" className="flex gap-2">
        {(['play', 'profile'] as const).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            className={`btn ${tab === k ? 'btn-primary' : ''}`}
            onClick={() => setTab(k)}
          >
            {t(k === 'play' ? 'op.play' : 'op.profile')}
          </button>
        ))}
      </div>
      {tab === 'play' ? <Play /> : <ValuesProfile />}
    </div>
  )
}

function Play() {
  const { t } = useApp()
  const [cards, setCards] = useState<OpinionCard[] | null>(null)
  const [i, setI] = useState(0)
  const [why, setWhy] = useState('')
  const [left, setLeft] = useState(ROUND_SECONDS)
  const [running, setRunning] = useState(false)
  const [stats, setStats] = useState({ n: 0, why: 0 })
  const [error, setError] = useState('')
  const busy = useRef(false)

  const start = useCallback(async () => {
    setError('')
    try {
      const d = await api.get<{ cards: OpinionCard[] }>('/api/opinions/deck')
      setCards(d.cards)
      setI(0)
      setStats({ n: 0, why: 0 })
      setLeft(ROUND_SECONDS)
      setRunning(d.cards.length > 0)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => {
    if (!running) return
    const id = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000)
    return () => window.clearInterval(id)
  }, [running])

  const card = cards && i < cards.length ? cards[i] : null

  const answer = useCallback(
    async (a: CardAnswer) => {
      if (!card || busy.current) return
      busy.current = true
      const w = a === 'skip' ? '' : why.trim()
      try {
        await api.post(`/api/opinions/cards/${card.id}/answer`, { answer: a, why: w || null })
        if (a !== 'skip') setStats((s) => ({ n: s.n + 1, why: s.why + (w.split(/\s+/).length >= 3 ? 1 : 0) }))
        setWhy('')
        setI((n) => n + 1)
      } catch (e) {
        setError((e as Error).message)
      } finally {
        busy.current = false
      }
    },
    [card, why],
  )

  useEffect(() => {
    if (!card) return
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement && e.target.value && e.key !== 'ArrowDown') return
      const a = keyToAnswer(card, e.key)
      if (a) {
        e.preventDefault()
        answer(a)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [card, answer])

  if (!cards)
    return (
      <section className="card space-y-3">
        <button className="btn btn-primary" onClick={start}>
          ▶ {t('op.start')}
        </button>
        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
      </section>
    )

  if (!card)
    return (
      <section className="card space-y-3" role="status">
        <p>{cards.length ? t('op.done', { n: stats.n, why: stats.why }) : t('op.empty')}</p>
        {cards.length > 0 && (
          <button className="btn" onClick={start}>
            {t('op.again')}
          </button>
        )}
      </section>
    )

  const [first, second]: [{ a: CardAnswer; label: string }, { a: CardAnswer; label: string }] =
    card.kind === 'statement'
      ? [
          { a: 'disagree', label: `👎 ${t('op.disagree')}` },
          { a: 'agree', label: `👍 ${t('op.agree')}` },
        ]
      : [
          { a: 'a', label: card.option_a ?? 'A' },
          { a: 'b', label: card.option_b ?? 'B' },
        ]

  return (
    <section className="card space-y-4" aria-live="polite">
      <div className="flex justify-between text-sm muted">
        <span>{t('op.progress', { n: i + 1, total: cards.length })}</span>
        <span>{left > 0 ? t('op.timer', { s: left }) : t('op.timeUp')}</span>
      </div>
      <p className="text-2xl font-medium text-center py-6">{card.text}</p>
      <label className="block text-sm">
        <span className="muted">{t('op.why')}</span>
        <input className="input w-full mt-1" value={why} maxLength={500} onChange={(e) => setWhy(e.target.value)} />
      </label>
      <div className="grid grid-cols-2 gap-3">
        <button className="btn py-4 text-lg" onClick={() => answer(first.a)}>
          {first.label}
        </button>
        <button className="btn py-4 text-lg" onClick={() => answer(second.a)}>
          {second.label}
        </button>
      </div>
      <div className="flex items-center justify-between">
        <button className="btn text-sm" onClick={() => answer('skip')}>
          {t('op.skipCard')}
        </button>
        <span className="text-xs muted">{t('op.keys')}</span>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
    </section>
  )
}

function ValuesProfile() {
  const { t } = useApp()
  const [p, setP] = useState<Profile | null>(null)
  const [undo, setUndo] = useState<ProfileItem | null>(null)

  useEffect(() => {
    api
      .get<Profile>('/api/opinions/profile')
      .then(setP)
      .catch(() => {})
  }, [])

  async function set(item: ProfileItem, a: CardAnswer) {
    setP(await api.put<Profile>(`/api/opinions/profile/${item.card_id}`, { answer: a }))
    setUndo(a === 'skip' ? item : null)
  }

  if (!p) return null
  return (
    <section className="space-y-4">
      {undo && (
        <p role="status" className="card text-sm flex items-center justify-between gap-2">
          {t('op.removed', { text: undo.text })}
          <button className="btn text-sm" onClick={() => set(undo, undo.answer)}>
            {t('op.undo')}
          </button>
        </p>
      )}
      {p.count === 0 ? (
        <p className="card muted">{t('op.profileEmpty')}</p>
      ) : (
        <>
          {p.version && p.updated_at && (
            <p className="text-xs muted">{t('op.version', { v: p.version, date: p.updated_at.slice(0, 10) })}</p>
          )}
          {p.areas.map((g) => (
            <div key={g.area} className="card space-y-2">
              <h2 className="font-medium">{g.label}</h2>
              <ul className="space-y-2">
                {g.items.map((it) => (
                  <li key={it.card_id} className="flex flex-wrap items-center gap-2">
                    <span className="flex-1 min-w-[12rem]">
                      {it.text}
                      {it.why && <span className="block text-sm muted">“{it.why}”</span>}
                    </span>
                    {(it.kind === 'statement'
                      ? ([
                          ['agree', t('op.agree')],
                          ['disagree', t('op.disagree')],
                        ] as const)
                      : ([
                          ['a', it.option_a ?? 'A'],
                          ['b', it.option_b ?? 'B'],
                        ] as const)
                    ).map(([a, label]) => (
                      <button
                        key={a}
                        aria-pressed={it.answer === a}
                        className={`btn text-sm ${it.answer === a ? 'btn-primary' : ''}`}
                        onClick={() => it.answer !== a && set(it, a)}
                      >
                        {label}
                      </button>
                    ))}
                    <button className="btn text-sm" onClick={() => set(it, 'skip')}>
                      {t('op.remove')}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </>
      )}
    </section>
  )
}
