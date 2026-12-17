import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { EmptyState, UndoBar } from '../components/ui'
import { useUndo } from '../components/ui/useUndo'
import type { Key } from '../lib/i18n'
import { TOPICS } from '../lib/dataset'
import { GOAL_STATUSES, type Goal, type GoalStatus, type GoalSuggestion } from '../lib/goals'

type Draft = { title: string; why: string; area: string; target_date: string; next_step: string }
const EMPTY: Draft = { title: '', why: '', area: 'other', target_date: '', next_step: '' }

export function Goals() {
  const { t } = useApp()
  const [goals, setGoals] = useState<Goal[]>([])
  const [suggestions, setSuggestions] = useState<GoalSuggestion[]>([])
  const [draft, setDraft] = useState<Draft>(EMPTY)
  const [editing, setEditing] = useState<number | null>(null)
  const [edit, setEdit] = useState<Draft>(EMPTY)
  const [error, setError] = useState('')

  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const { items: undoItems, schedule, undo } = useUndo()
  const load = useCallback(async () => {
    const [g, s] = await Promise.all([
      api.get<{ goals: Goal[] }>('/api/goals'),
      api.get<GoalSuggestion[]>('/api/goals/suggestions'),
    ])
    setGoals(g.goals)
    setSuggestions(s)
  }, [])

  useEffect(() => {
    load().catch((e) => setError((e as Error).message))
  }, [load])

  const run = async (p: Promise<unknown>) => {
    setError('')
    try {
      await p
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function add(e: FormEvent) {
    e.preventDefault()
    if (!draft.title.trim()) return
    run(api.post('/api/goals', { ...draft, target_date: draft.target_date || null })).then(() => setDraft(EMPTY))
  }

  function saveEdit(e: FormEvent, id: number) {
    e.preventDefault()
    run(api.patch(`/api/goals/${id}`, { ...edit, target_date: edit.target_date || null })).then(() => setEditing(null))
  }

  const areaSelect = (value: string, onChange: (v: string) => void, id: string) => (
    <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
      {TOPICS.map((a) => (
        <option key={a} value={a}>
          {t(`area.${a}` as Key)}
        </option>
      ))}
    </select>
  )

  const fields = (d: Draft, set: (d: Draft) => void, prefix: string) => (
    <div className="grid gap-2 sm:grid-cols-2">
      <label className="sm:col-span-2">
        {t('goals.title')}
        <input
          className="input mt-1"
          value={d.title}
          maxLength={200}
          required
          onChange={(e) => set({ ...d, title: e.target.value })}
        />
      </label>
      <label className="sm:col-span-2">
        {t('goals.why')}
        <textarea
          className="input mt-1"
          value={d.why}
          maxLength={2000}
          onChange={(e) => set({ ...d, why: e.target.value })}
        />
      </label>
      <label htmlFor={`${prefix}-area`}>
        {t('goals.area')}
        {areaSelect(d.area, (v) => set({ ...d, area: v }), `${prefix}-area`)}
      </label>
      <label>
        {t('goals.target')}
        <input
          className="input mt-1"
          type="date"
          value={d.target_date}
          onChange={(e) => set({ ...d, target_date: e.target.value })}
        />
      </label>
      <label className="sm:col-span-2">
        {t('goals.nextStep')}
        <input
          className="input mt-1"
          value={d.next_step}
          maxLength={2000}
          onChange={(e) => set({ ...d, next_step: e.target.value })}
        />
      </label>
    </div>
  )

  return (
    <section className="space-y-4" aria-labelledby="goals-h">
      <h1 id="goals-h" className="text-2xl font-semibold">
        {t('goals.heading')}
      </h1>
      <p className="muted">{t('goals.intro')}</p>
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}

      {suggestions.map((s) => (
        <div key={s.fact_id} className="card space-y-2" role="group" aria-label={t('goals.suggestion')}>
          <p>{t('goals.suggest', { title: s.title, n: s.mentions })}</p>
          <div className="flex gap-2">
            <button
              className="btn btn-primary !py-1"
              onClick={() => run(api.post(`/api/goals/suggestions/${s.fact_id}/accept`))}
            >
              {t('goals.makeGoal')}
            </button>
            <button className="btn !py-1" onClick={() => run(api.post(`/api/goals/suggestions/${s.fact_id}/dismiss`))}>
              {t('goals.notNow')}
            </button>
          </div>
        </div>
      ))}

      {goals.length === 0 && <EmptyState icon="🎯" title={t('goals.empty')} hint={t('goals.emptyHint')} />}
      <ul className="space-y-3">
        {goals
          .filter((g) => !hidden.has(g.id))
          .map((g) => (
            <li key={g.id} className={`card space-y-2 ${g.status !== 'active' ? 'opacity-75' : ''}`}>
              {editing === g.id ? (
                <form className="space-y-2" onSubmit={(e) => saveEdit(e, g.id)}>
                  {fields(edit, setEdit, `g${g.id}`)}
                  <div className="flex gap-2">
                    <button className="btn btn-primary !py-1">{t('common.save')}</button>
                    <button type="button" className="btn !py-1" onClick={() => setEditing(null)}>
                      {t('common.cancel')}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <div className="flex flex-wrap items-baseline gap-2">
                    <h3 className="text-lg font-semibold">{g.title}</h3>
                    <span className="chip">{t(`area.${g.area}` as Key)}</span>
                    {g.target_date && <span className="chip">🎯 {g.target_date}</span>}
                    <label className="ml-auto text-sm">
                      <span className="sr-only">{t('goals.status')}</span>
                      <select
                        className="input !w-auto !py-1"
                        value={g.status}
                        onChange={(e) => run(api.patch(`/api/goals/${g.id}`, { status: e.target.value as GoalStatus }))}
                      >
                        {GOAL_STATUSES.map((st) => (
                          <option key={st} value={st}>
                            {t(`goals.status.${st}` as Key)}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {g.why && <p className="whitespace-pre-wrap">“{g.why}”</p>}
                  {g.next_step && (
                    <p className="text-sm">
                      <strong>{t('goals.nextStep')}:</strong> {g.next_step}
                    </p>
                  )}
                  <p className="text-sm muted">
                    {t('goals.progress', { n: g.progress.linked_entries })}
                    {g.progress.last_activity ? ` · ${t('goals.last', { date: g.progress.last_activity })}` : ''}
                  </p>
                  {g.links.length > 0 && (
                    <details className="text-sm">
                      <summary className="cursor-pointer">
                        {t('goals.links', { n: g.links.length })}
                        {g.progress.suggested_links > 0 &&
                          ` · ${t('goals.toCheck', { n: g.progress.suggested_links })}`}
                      </summary>
                      <ul className="mt-2 space-y-1">
                        {g.links.map((l) => (
                          <li key={l.entry_id} className="flex flex-wrap items-center gap-2">
                            <span className="muted">{l.created_at.slice(0, 10)}</span>
                            <span className="flex-1">{l.preview}</span>
                            {l.status === 'suggested' ? (
                              <>
                                <span className="chip">{t('goals.suggested')}</span>
                                <button
                                  className="underline"
                                  onClick={() =>
                                    run(api.put(`/api/goals/${g.id}/links/${l.entry_id}`, { status: 'confirmed' }))
                                  }
                                >
                                  {t('goals.confirmLink')}
                                </button>
                              </>
                            ) : (
                              <span className="chip">✓</span>
                            )}
                            <button
                              className="underline"
                              onClick={() =>
                                run(api.put(`/api/goals/${g.id}/links/${l.entry_id}`, { status: 'unlinked' }))
                              }
                            >
                              {t('goals.unlink')}
                            </button>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  <div className="flex gap-3 text-sm">
                    <button
                      className="underline"
                      onClick={() => {
                        setEditing(g.id)
                        setEdit({
                          title: g.title,
                          why: g.why,
                          area: g.area,
                          target_date: g.target_date ?? '',
                          next_step: g.next_step,
                        })
                      }}
                    >
                      {t('common.edit')}
                    </button>
                    <button
                      className="underline text-danger-text"
                      onClick={() => {
                        setHidden((h) => new Set(h).add(g.id))
                        schedule(
                          t('goals.deleted'),
                          () => api.del(`/api/goals/${g.id}`),
                          () =>
                            setHidden((h) => {
                              const n = new Set(h)
                              n.delete(g.id)
                              return n
                            }),
                        )
                      }}
                    >
                      {t('common.delete')}
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
      </ul>
      <form className="card space-y-2" onSubmit={add} aria-labelledby="goal-new">
        <h2 id="goal-new" className="font-semibold">
          {t('goals.new')}
        </h2>
        {fields(draft, setDraft, 'new')}
        <button className="btn btn-primary" disabled={!draft.title.trim()}>
          {t('goals.add')}
        </button>
      </form>
      <UndoBar items={undoItems} undo={undo} />
    </section>
  )
}
