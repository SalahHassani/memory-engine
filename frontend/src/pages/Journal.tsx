import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api, type Entry } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { Recorder } from '../lib/recorder'
import type { Question } from '../lib/interview'
import { LinkSource, PhotoEntry } from '../components/PhotoEntry'
import { LinkForm } from '../components/LinkForm'
import { TalkWalkButton } from '../components/TalkWalk'
import { EntryTags } from '../components/EntryTags'
import { QualityCards } from '../components/QualityCards'
import { EmptyState, ErrorNote, UndoBar } from '../components/ui'
import { useUndo } from '../components/ui/useUndo'
import { JournalCalendar, OnThisDay } from '../components/JournalExtras'
import { TOPICS } from '../lib/dataset'

type Hit = { id: string; kind: string; text: string; date: string | null; score: number }

export function Journal() {
  const { t } = useApp()
  const [entries, setEntries] = useState<Entry[]>([])
  const [text, setText] = useState('')
  const [kind, setKind] = useState('text')
  const [sens, setSens] = useState('normal')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<Hit[] | null>(null)
  const [semantic, setSemantic] = useState(true)
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<number | null>(null)
  const [editText, setEditText] = useState('')
  const [audio, setAudio] = useState<Record<string, string>>({})
  const [checkinQ, setCheckinQ] = useState<Question | null>(null)
  const [useQ, setUseQ] = useState(true)
  const rec = useRef(new Recorder())
  const photoInput = useRef<HTMLInputElement>(null)
  const [showLink, setShowLink] = useState(false)
  const [source, setSource] = useState('')
  const [topic, setTopic] = useState('')
  const [person, setPerson] = useState('')
  const [mood, setMood] = useState('')
  const [view, setView] = useState<'list' | 'calendar'>('list')
  const [older, setOlder] = useState<Entry[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const { items: undoItems, schedule, undo } = useUndo()
  const PAGE_SIZE = 100

  // A check-in can answer one question from the weakest life area (Phase 2 coverage map).
  useEffect(() => {
    if (kind !== 'checkin' || checkinQ) return
    api
      .get<{ question: Question | null }>('/api/interview/checkin-question')
      .then((r) => setCheckinQ(r.question))
      .catch(() => setCheckinQ(null))
  }, [kind, checkinQ])

  const filterQuery = useCallback(() => {
    const q = new URLSearchParams()
    if (from) q.set('day_from', from)
    if (to) q.set('day_to', to)
    if (source) q.set('source', source)
    if (person.trim()) q.set('tag', `person:${person.trim()}`)
    else if (topic) q.set('tag', `topic:${topic}`)
    if (mood.trim()) q.set('mood', mood.trim())
    q.set('limit', String(PAGE_SIZE))
    return q
  }, [from, to, source, topic, person, mood])

  const load = useCallback(async () => {
    const list = await api.get<Entry[]>(`/api/entries?${filterQuery()}`)
    setEntries(list)
    setOlder([])
    setHasMore(list.length >= PAGE_SIZE)
    return list
  }, [filterQuery])

  async function loadOlder() {
    const all = [...entries, ...older]
    const last = all[all.length - 1]
    if (!last) return
    const q = filterQuery()
    q.set('before_id', String(last.id))
    const more = await api.get<Entry[]>(`/api/entries?${q}`)
    setOlder((o) => [...o, ...more])
    setHasMore(more.length >= PAGE_SIZE)
  }

  // Poll while something is being transcribed or learned in the background.
  useEffect(() => {
    let n = 0
    let timer: number
    const tick = async () => {
      const list = await load().catch(() => [])
      const pending = list.some(
        (e) =>
          e.status === 'pending_transcription' || (e.status === 'new' && Date.now() - Date.parse(e.created_at) < 60000),
      )
      if (pending && n++ < 120) timer = window.setTimeout(tick, 2500)
    }
    tick()
    return () => window.clearTimeout(timer)
  }, [load])

  useEffect(() => () => Object.values(audio).forEach((u) => URL.revokeObjectURL(u)), [audio])

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!text.trim()) return
    setError('')
    try {
      if (kind === 'checkin' && checkinQ && useQ) {
        await api.post(`/api/interview/questions/${checkinQ.id}/answer`, { text, kind, sensitivity: sens })
        setCheckinQ(null)
      } else await api.post('/api/entries', { text, kind, sensitivity: sens })
      setText('')
      setFrom('')
      setTo('')
      window.dispatchEvent(new CustomEvent('me:captured'))
      await load()
      window.setTimeout(load, 4000)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function addPhoto(file: File | undefined) {
    if (!file) return
    setError('')
    const fd = new FormData()
    fd.append('photo', file, 'photo')
    fd.append('caption', text.trim())
    try {
      await api.post('/api/entries/photo', fd)
      setText('')
      await load()
      window.setTimeout(load, 4000) // the local model's question arrives a little later
    } catch (err) {
      setError((err as Error).message)
    } finally {
      if (photoInput.current) photoInput.current.value = ''
    }
  }

  async function toggleRecord() {
    setError('')
    if (!recording) {
      try {
        await rec.current.start()
        setRecording(true)
      } catch {
        setError(t('home.micDenied'))
      }
      return
    }
    setRecording(false)
    const blob = await rec.current.stop()
    const fd = new FormData()
    fd.append('audio', blob, 'note.webm')
    try {
      await api.post('/api/entries/voice', fd)
      await load()
      window.setTimeout(load, 3000)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function search(e: FormEvent) {
    e.preventDefault()
    if (!query.trim()) return setHits(null)
    const r = await api.get<{ semantic: boolean; results: Hit[] }>(
      `/api/search?q=${encodeURIComponent(query)}&kinds=entry,episode`,
    )
    setSemantic(r.semantic)
    setHits(r.results)
  }

  function remove(id: number) {
    // Undo instead of a confirm dialog: the entry disappears now and is deleted after a few seconds.
    setHidden((h) => new Set(h).add(id))
    schedule(
      t('journal.deleted'),
      () => api.del(`/api/entries/${id}`),
      () =>
        setHidden((h) => {
          const n = new Set(h)
          n.delete(id)
          return n
        }),
    )
  }

  async function saveEdit(id: number) {
    await api.patch(`/api/entries/${id}`, { text: editText })
    setEditing(null)
    load()
  }

  async function learn(id: number) {
    try {
      await api.post(`/api/entries/${id}/learn`)
      load()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function play(mediaId: string) {
    if (audio[mediaId]) return
    const blob = await api.blob(`/api/vault/${mediaId}`)
    setAudio((a) => ({ ...a, [mediaId]: URL.createObjectURL(blob) }))
  }

  const shown = [...entries, ...older].filter((e) => !hidden.has(e.id))
  const filtered = !!(source || topic || person.trim() || mood.trim() || from || to)
  const byDay = shown.reduce<Record<string, Entry[]>>((acc, e) => {
    const d = new Date(e.created_at).toLocaleDateString()
    ;(acc[d] ||= []).push(e)
    return acc
  }, {})

  const statusChip = (e: Entry) => {
    const map: Record<string, Key> = {
      pending_transcription: 'journal.transcribing',
      processed: 'journal.learned',
      new: 'journal.new',
      failed: 'journal.failed',
    }
    return <span className="chip">{t(map[e.status] ?? 'journal.new')}</span>
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('journal.title')}</h1>

      <form onSubmit={save} className="card space-y-3">
        {kind === 'checkin' && checkinQ && (
          <div className="rounded-lg bg-accent-50 dark:bg-accent-950/40 p-3 text-sm space-y-1">
            <p className="font-medium">{t('journal.checkinQuestion')}</p>
            <p>{checkinQ.text}</p>
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={useQ} onChange={(e) => setUseQ(e.target.checked)} />
              {t('journal.answerQuestion')}
            </label>
          </div>
        )}
        <label className="block">
          <span className="text-sm font-medium">{t('journal.write')}</span>
          <textarea
            className="input mt-1 min-h-28"
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={50000}
          />
        </label>
        <div className="flex flex-wrap gap-3 items-end">
          <label className="text-sm">
            {t('journal.kind')}
            <select className="input !w-auto ml-2" value={kind} onChange={(e) => setKind(e.target.value)}>
              {['text', 'checkin', 'reflection'].map((k) => (
                <option key={k} value={k}>
                  {t(`kind.${k}` as Key)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            {t('journal.sensitivity')}
            <select className="input !w-auto ml-2" value={sens} onChange={(e) => setSens(e.target.value)}>
              {['normal', 'private', 'secret'].map((k) => (
                <option key={k} value={k}>
                  {t(`sens.${k}` as Key)}
                </option>
              ))}
            </select>
          </label>
          <button className="btn btn-primary" disabled={!text.trim()}>
            {t('journal.save')}
          </button>
          <button
            type="button"
            className={`btn ${recording ? 'btn-danger' : ''}`}
            onClick={toggleRecord}
            disabled={!Recorder.supported()}
            aria-pressed={recording}
          >
            {recording ? '⏹ ' + t('journal.stop') : '🎙️ ' + t('journal.record')}
          </button>
          <button type="button" className="btn" onClick={() => photoInput.current?.click()}>
            📷 {t('photo.add')}
          </button>
          <input
            ref={photoInput}
            type="file"
            accept="image/*"
            className="hidden"
            aria-label={t('photo.add')}
            onChange={(e) => addPhoto(e.target.files?.[0])}
          />
          <TalkWalkButton
            onSaved={() => {
              load()
              window.setTimeout(load, 5000)
            }}
            onError={setError}
          />
          <button type="button" className="btn" onClick={() => setShowLink((v) => !v)} aria-expanded={showLink}>
            🔗 {t('link.add')}
          </button>
        </div>
        <ErrorNote error={error} />
      </form>
      {showLink && (
        <LinkForm
          onSaved={() => {
            setShowLink(false)
            load()
          }}
          onCancel={() => setShowLink(false)}
        />
      )}

      <div className="card space-y-3">
        <form onSubmit={search} className="flex gap-2">
          <input
            className="input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('journal.search')}
            aria-label={t('journal.search')}
          />
          <button className="btn">🔎</button>
          {hits && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setHits(null)
                setQuery('')
              }}
            >
              {t('journal.clear')}
            </button>
          )}
        </form>
        <div className="flex flex-wrap gap-3 text-sm">
          <label>
            {t('journal.from')}{' '}
            <input type="date" className="input !w-auto" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label>
            {t('journal.to')}{' '}
            <input type="date" className="input !w-auto" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
          <label>
            {t('journal.source')}{' '}
            <select className="input !w-auto" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="">{t('journal.all')}</option>
              {['journal', 'voice', 'photo', 'life_story', 'opinion', 'practice'].map((x) => (
                <option key={x} value={x}>
                  {t(`journal.src.${x}` as Key)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('journal.topic')}{' '}
            <select className="input !w-auto" value={topic} onChange={(e) => setTopic(e.target.value)}>
              <option value="">{t('journal.all')}</option>
              {TOPICS.filter((x) => x !== 'other').map((x) => (
                <option key={x} value={x}>
                  {t(`area.${x}` as Key)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('journal.person')}{' '}
            <input
              className="input !w-32"
              placeholder={t('tags.rolePlaceholder')}
              value={person}
              onChange={(e) => setPerson(e.target.value)}
            />
          </label>
          <label>
            {t('journal.mood')} <input className="input !w-28" value={mood} onChange={(e) => setMood(e.target.value)} />
          </label>
          <div className="ml-auto flex gap-1" role="group" aria-label={t('journal.view')}>
            {(['list', 'calendar'] as const).map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={view === v}
                className={`btn text-sm ${view === v ? 'btn-primary' : ''}`}
                onClick={() => setView(v)}
              >
                {t(`journal.view.${v}` as Key)}
              </button>
            ))}
          </div>
        </div>
        {hits && (
          <div>
            <h2 className="font-medium">{t('journal.results')}</h2>
            {!semantic && <p className="text-xs muted">{t('journal.searchHint')}</p>}
            <ul className="mt-2 space-y-2">
              {hits.map((h) => (
                <li key={h.id} className="text-sm border-l-2 border-accent-300 pl-3">
                  <span className="muted text-xs">
                    {h.date} · {h.kind} · {(h.score * 100).toFixed(0)}%
                  </span>
                  <p className="whitespace-pre-wrap">{h.text}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <QualityCards onChange={load} />
      <OnThisDay />
      {view === 'calendar' && (
        <JournalCalendar
          onPick={(d) => {
            setFrom(d)
            setTo(d)
            setView('list')
          }}
        />
      )}
      {shown.length === 0 &&
        (filtered ? (
          <EmptyState icon="🔎" title={t('journal.noMatch')} hint={t('journal.noMatchHint')} />
        ) : (
          <EmptyState icon="📓" title={t('journal.empty')} hint={t('journal.emptyHint')} />
        ))}
      {Object.entries(byDay).map(([day, list]) => (
        <section key={day} aria-label={day}>
          <h2 className="text-sm font-semibold muted mb-2">{day}</h2>
          <ul className="space-y-2">
            {list.map((e) => (
              <li key={e.id} className="card">
                <div className="flex flex-wrap items-center gap-2 text-xs muted">
                  <span>{new Date(e.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                  <span className="chip">{t(`kind.${e.kind}` as Key)}</span>
                  {e.kind === 'talk_walk' && e.meta?.of != null && Number(e.meta.of) > 1 && (
                    <span className="chip">
                      {t('walk.part', { part: Number(e.meta.part), of: Number(e.meta.of) })}
                      {typeof e.meta.topic === 'string' && e.meta.topic !== 'other' && ` · ${e.meta.topic}`}
                    </span>
                  )}
                  {e.sensitivity !== 'normal' && <span className="chip">🔐 {t(`sens.${e.sensitivity}` as Key)}</span>}
                  {statusChip(e)}
                  {e.mood && <span className="chip">{e.mood}</span>}
                  <span className="ml-auto flex gap-2">
                    {e.media_id && (e.kind === 'voice' || e.kind === 'talk_walk') && (
                      <button className="underline" onClick={() => play(e.media_id!)}>
                        ▶ {t('journal.play')}
                      </button>
                    )}
                    {e.status === 'new' && (
                      <button className="underline" onClick={() => learn(e.id)}>
                        {t('journal.learn')}
                      </button>
                    )}
                    <button
                      className="underline"
                      onClick={() => {
                        setEditing(e.id)
                        setEditText(e.text)
                      }}
                    >
                      {t('journal.edit')}
                    </button>
                    <button className="underline text-danger-text" onClick={() => remove(e.id)}>
                      {t('journal.delete')}
                    </button>
                  </span>
                </div>
                {e.kind === 'photo' && (
                  <PhotoEntry entry={e} onChange={(n) => setEntries((xs) => xs.map((x) => (x.id === n.id ? n : x)))} />
                )}
                {e.kind === 'link' && <LinkSource entry={e} />}
                {e.media_id && audio[e.media_id] && <audio className="mt-2 w-full" controls src={audio[e.media_id]} />}
                {editing === e.id ? (
                  <div className="mt-2 space-y-2">
                    <textarea
                      className="input min-h-24"
                      value={editText}
                      onChange={(ev) => setEditText(ev.target.value)}
                    />
                    <div className="flex gap-2">
                      <button className="btn btn-primary" onClick={() => saveEdit(e.id)}>
                        {t('memory.save')}
                      </button>
                      <button className="btn" onClick={() => setEditing(null)}>
                        {t('memory.cancel')}
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className="mt-2 whitespace-pre-wrap">
                    {e.text || <span className="muted italic">{t('journal.transcribing')}</span>}
                  </p>
                )}
                {e.tags && (
                  <EntryTags
                    entryId={e.id}
                    tags={e.tags}
                    onChange={(tags) => setEntries((xs) => xs.map((x) => (x.id === e.id ? { ...x, tags } : x)))}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      {hasMore && (
        <button className="btn w-full" onClick={loadOlder}>
          {t('journal.older')}
        </button>
      )}
      <UndoBar items={undoItems} undo={undo} />
    </div>
  )
}
