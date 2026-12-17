import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { Recorder } from '../lib/recorder'
import type { Chapter } from '../lib/collect'

type Sensitivity = 'normal' | 'private' | 'secret'

/** Life Story (Phase 4 spec 3.1): chapters of guided questions, pause any time, summary at the end. */
export function LifeStory() {
  const { t } = useApp()
  const [list, setList] = useState<Chapter[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)

  const load = () =>
    api
      .get<{ chapters: Chapter[] }>('/api/life-story')
      .then((r) => setList(r.chapters))
      .catch(() => {})
  useEffect(() => {
    load()
  }, [])

  if (open)
    return (
      <ChapterView
        chapterKey={open}
        onBack={() => {
          setOpen(null)
          load()
        }}
      />
    )

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-xl font-semibold">📖 {t('ls.title')}</h1>
        <p className="text-sm muted">{t('ls.intro')}</p>
      </header>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {list?.map((c) => (
          <li key={c.key}>
            <button className="card w-full text-left space-y-2 hover:shadow" onClick={() => setOpen(c.key)}>
              <span className="flex justify-between gap-2">
                <span className="font-medium">{c.title}</span>
                <span className="text-sm muted">{c.status === 'done' ? '✓' : `${c.progress}%`}</span>
              </span>
              <span
                className="block h-2 rounded-full bg-[var(--color-line)] overflow-hidden"
                role="progressbar"
                aria-label={t('ls.progressOf', { title: c.title, p: c.progress })}
                aria-valuenow={c.progress}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <span className="block h-full bg-accent-500" style={{ width: `${c.progress}%` }} />
              </span>
              <span className="block text-xs muted">{t(`ls.status.${c.status}`)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function ChapterView({ chapterKey, onBack }: { chapterKey: string; onBack: () => void }) {
  const { t } = useApp()
  const [c, setC] = useState<Chapter | null>(null)
  const [text, setText] = useState('')
  const [sens, setSens] = useState<Sensitivity>('normal')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [recording, setRecording] = useState(false)
  const rec = useRef<Recorder | null>(null)

  useEffect(() => {
    api
      .get<Chapter>(`/api/life-story/${chapterKey}`)
      .then((r) => {
        setC(r)
        if (r.status === 'summary' && r.summary_draft) setText(r.summary_draft)
      })
      .catch((e) => setError((e as Error).message))
  }, [chapterKey])

  async function run(fn: () => Promise<Chapter>) {
    setBusy(true)
    setError('')
    try {
      const next = await fn()
      setC(next)
      setText('')
      setSens('normal')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const submit = (skip = false) =>
    c?.next_index != null &&
    run(() =>
      api.post<Chapter>(`/api/life-story/${chapterKey}/answer`, {
        index: c.next_index,
        text: skip ? null : text,
        skip,
        sensitivity: sens,
      }),
    )

  async function dictate() {
    if (recording) {
      const blob = await rec.current!.stop()
      rec.current = null
      setRecording(false)
      if (!blob.size) return
      setBusy(true)
      const fd = new FormData()
      fd.append('audio', blob, 'answer.webm')
      try {
        const r = await api.post<{ text: string }>('/api/life-story/dictate', fd)
        setText((old) => (old ? `${old} ${r.text}` : r.text))
      } catch (e) {
        setError((e as Error).message)
      } finally {
        setBusy(false)
      }
      return
    }
    try {
      rec.current = new Recorder()
      await rec.current.start()
      setRecording(true)
    } catch {
      setError(t('capture.errMic'))
    }
  }

  async function draft() {
    setBusy(true)
    setError('')
    try {
      setText((await api.post<{ draft: string }>(`/api/life-story/${chapterKey}/draft`)).draft)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (!c) return error ? <p role="alert">{error}</p> : null

  return (
    <div className="space-y-4">
      <button className="btn text-sm" onClick={onBack}>
        ← {t('ls.back')}
      </button>
      <header className="space-y-2">
        <h1 className="text-xl font-semibold">
          {c.title} · {c.progress}%
        </h1>
        <span className="block h-2 rounded-full bg-[var(--color-line)] overflow-hidden" aria-hidden>
          <span className="block h-full bg-accent-500" style={{ width: `${c.progress}%` }} />
        </span>
      </header>

      {c.status === 'done' && (
        <section className="card space-y-2">
          <h2 className="font-medium">{t('ls.yourSummary')}</h2>
          <p className="whitespace-pre-wrap">{c.summary}</p>
        </section>
      )}

      {c.next_question && (
        <section className="card space-y-3">
          <p className="text-sm muted">{t('ls.question', { n: (c.next_index ?? 0) + 1, total: c.total })}</p>
          <p id="ls-q" className="text-lg font-medium">
            {c.next_question}
          </p>
          <textarea
            className="input w-full"
            rows={5}
            aria-labelledby="ls-q"
            value={text}
            placeholder={t('ls.placeholder')}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-primary" disabled={busy || !text.trim()} onClick={() => submit()}>
              {t('ls.save')}
            </button>
            <button
              className={`btn ${recording ? 'bg-danger-600 text-white' : ''}`}
              aria-pressed={recording}
              disabled={!Recorder.supported() || (busy && !recording)}
              onClick={dictate}
            >
              🎙 {recording ? t('ls.stopDictate') : t('ls.dictate')}
            </button>
            <button className="btn" disabled={busy} onClick={() => submit(true)}>
              {t('ls.skip')}
            </button>
            <label className="text-sm flex items-center gap-1">
              <span className="muted">{t('journal.sensitivity')}</span>
              <select className="input" value={sens} onChange={(e) => setSens(e.target.value as Sensitivity)}>
                {(['normal', 'private', 'secret'] as const).map((v) => (
                  <option key={v} value={v}>
                    {t(`sens.${v}`)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="text-xs muted">{t('ls.pauseHint')}</p>
        </section>
      )}

      {c.status === 'summary' && (
        <section className="card space-y-3">
          <h2 className="font-medium">{t('ls.summaryTitle')}</h2>
          <p className="text-sm muted">{t('ls.summaryIntro')}</p>
          <textarea
            className="input w-full"
            rows={7}
            aria-label={t('ls.summaryTitle')}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex flex-wrap gap-2">
            <button
              className="btn btn-primary"
              disabled={busy || !text.trim()}
              onClick={() => run(() => api.post<Chapter>(`/api/life-story/${chapterKey}/summary`, { text }))}
            >
              {t('ls.saveSummary')}
            </button>
            <button className="btn" disabled={busy} onClick={draft}>
              ✨ {t('ls.draft')}
            </button>
          </div>
        </section>
      )}

      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}

      {!!c.answers?.length && (
        <details className="card">
          <summary className="cursor-pointer font-medium">{t('ls.answers', { n: c.answered })}</summary>
          <ol className="mt-3 space-y-3">
            {c.answers.map((a) => (
              <li key={a.id}>
                <p className="text-sm muted">{a.question}</p>
                <p className="whitespace-pre-wrap">{a.answer ?? t('ls.skipped')}</p>
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  )
}
