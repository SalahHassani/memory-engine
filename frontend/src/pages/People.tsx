import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Person } from '../lib/collect'

type Next = { person: Person; question: string } | null

/** People map (Phase 4 spec 3.5, 6): roles and names, names stay on this computer. */
export function People({ embedded = false }: { embedded?: boolean } = {}) {
  const { t } = useApp()
  const [people, setPeople] = useState<Person[] | null>(null)
  const [next, setNext] = useState<Next>(null)
  const [answer, setAnswer] = useState('')
  const [form, setForm] = useState({ display_name: '', role: '', notes: '' })
  const [removed, setRemoved] = useState<Person | null>(null)
  const [saved, setSaved] = useState(false)

  const load = () => {
    api
      .get<{ people: Person[] }>('/api/people')
      .then((r) => setPeople(r.people))
      .catch(() => {})
    api
      .get<{ next: Next }>('/api/people/next-question')
      .then((r) => setNext(r.next))
      .catch(() => {})
  }
  useEffect(load, [])

  async function add(e: FormEvent) {
    e.preventDefault()
    if (!form.display_name.trim()) return
    await api.post('/api/people', form)
    setForm({ display_name: '', role: '', notes: '' })
    load()
  }

  async function tell(e: FormEvent) {
    e.preventDefault()
    if (!next || !answer.trim()) return
    await api.post(`/api/people/${next.person.id}/answer`, { text: answer })
    setAnswer('')
    setSaved(true)
    load()
  }

  async function remove(p: Person) {
    await api.del(`/api/people/${p.id}`)
    setRemoved(p)
    load()
  }

  async function undo() {
    if (!removed) return
    await api.post(`/api/people/${removed.id}/restore`)
    setRemoved(null)
    load()
  }

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        {embedded ? (
          <h2 className="text-xl font-semibold">👥 {t('pp.title')}</h2>
        ) : (
          <h1 className="text-xl font-semibold">👥 {t('pp.title')}</h1>
        )}
        <p className="text-sm muted">{t('pp.intro')}</p>
      </header>

      {next && (
        <form onSubmit={tell} className="card space-y-2">
          <p id="pp-q" className="font-medium">
            {next.question}
          </p>
          <textarea
            className="input w-full"
            rows={3}
            aria-labelledby="pp-q"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
          />
          <button className="btn btn-primary" disabled={!answer.trim()}>
            {t('pp.tell')}
          </button>
          {saved && (
            <p role="status" className="text-sm">
              {t('dq.saved')}
            </p>
          )}
        </form>
      )}

      {removed && (
        <p role="status" className="card text-sm flex items-center justify-between gap-2">
          {t('pp.removed', { name: removed.display_name })}
          <button className="btn text-sm" onClick={undo}>
            {t('op.undo')}
          </button>
        </p>
      )}

      {people && people.length === 0 && <p className="card muted">{t('pp.empty')}</p>}
      <ul className="grid gap-3 sm:grid-cols-2">
        {people?.map((p) => (
          <PersonCard key={p.id} person={p} onRemove={() => remove(p)} />
        ))}
      </ul>

      <form onSubmit={add} className="card space-y-2" aria-labelledby="pp-add">
        <h2 id="pp-add" className="font-medium">
          {t('pp.add')}
        </h2>
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="text-sm">
            <span className="muted">{t('pp.name')}</span>
            <input
              className="input w-full"
              value={form.display_name}
              onChange={(e) => setForm({ ...form, display_name: e.target.value })}
            />
          </label>
          <label className="text-sm">
            <span className="muted">{t('pp.role')}</span>
            <input
              className="input w-full"
              placeholder={t('pp.rolePlaceholder')}
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value })}
            />
          </label>
        </div>
        <button className="btn" disabled={!form.display_name.trim()}>
          {t('pp.addButton')}
        </button>
      </form>
    </div>
  )
}

function PersonCard({ person, onRemove }: { person: Person; onRemove: () => void }) {
  const { t } = useApp()
  const [notes, setNotes] = useState(person.notes)
  const [role, setRole] = useState(person.role)
  const dirty = notes !== person.notes || role !== person.role

  return (
    <li className="card space-y-2">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-medium">{person.display_name}</span>
        <span className="text-xs muted">
          {person.mentions === 1 ? t('pp.mention1') : t('pp.mentions', { n: person.mentions })}
        </span>
      </div>
      <label className="block text-sm">
        <span className="muted">{t('pp.role')}</span>
        <input className="input w-full" value={role} onChange={(e) => setRole(e.target.value)} />
      </label>
      <label className="block text-sm">
        <span className="muted">{t('pp.notes')}</span>
        <textarea className="input w-full" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <div className="flex gap-2">
        {dirty && (
          <button
            className="btn btn-primary text-sm"
            onClick={() => api.patch(`/api/people/${person.id}`, { role, notes }).catch(() => {})}
          >
            {t('pp.save')}
          </button>
        )}
        <button className="btn text-sm" onClick={onRemove}>
          {t('op.remove')}
        </button>
      </div>
    </li>
  )
}
