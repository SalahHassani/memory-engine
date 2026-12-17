import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { speak, stopSpeaking, ttsSupported, type Viseme } from '../lib/tts'
import { Avatar } from '../components/Avatar/Avatar'
import type { Coverage, Question } from '../lib/interview'

export function Interview() {
  const { t } = useApp()
  const [cov, setCov] = useState<Coverage | null>(null)
  const loadCoverage = useCallback(() => api.get<Coverage>('/api/interview/coverage').then(setCov), [])
  useEffect(() => {
    loadCoverage()
  }, [loadCoverage])

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold">{t('interview.title')}</h1>
      <Session onAnswered={loadCoverage} />
      {cov && <CoverageMap cov={cov} />}
    </div>
  )
}

export function CoverageMap({ cov }: { cov: Coverage }) {
  const { t } = useApp()
  const reduce = useReducedMotion()
  const label = cov.areas.find((a) => a.area === cov.weakest[0])?.label
  return (
    <section className="card space-y-3" aria-labelledby="cov-h">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 id="cov-h" className="font-medium mr-auto">
          {t('interview.coverage')}
        </h2>
        <span className="text-sm muted">{t('interview.coverageHint', { n: cov.target_per_area })}</span>
      </div>
      {label && <p className="text-sm">{t('interview.weakest', { area: label })}</p>}
      <ul className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
        {cov.areas.map((a) => (
          <motion.li
            key={a.area}
            data-weak={a.weak || undefined}
            className={`rounded-xl border p-3 space-y-2 ${
              a.weak
                ? 'border-amber-400 bg-amber-50 dark:bg-amber-950/40 shadow-[0_0_14px_rgba(251,191,36,0.55)]'
                : 'border-[var(--color-line)]'
            }`}
            animate={
              a.weak && !reduce
                ? { boxShadow: ['0 0 6px rgba(251,191,36,.35)', '0 0 16px rgba(251,191,36,.7)'] }
                : undefined
            }
            transition={a.weak && !reduce ? { duration: 1.6, repeat: Infinity, repeatType: 'reverse' } : undefined}
          >
            <div className="flex items-baseline gap-2">
              <span className="font-medium text-sm mr-auto">{a.label}</span>
              <span className="text-sm tabular-nums" aria-label={t('interview.approvedN', { n: a.approved })}>
                {a.approved}
              </span>
            </div>
            <div
              className="h-1.5 rounded-full bg-black/10 dark:bg-white/10 overflow-hidden"
              role="meter"
              aria-label={a.label}
              aria-valuemin={0}
              aria-valuemax={cov.target_per_area}
              aria-valuenow={Math.min(a.approved, cov.target_per_area)}
            >
              <div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.round(a.level * 100)}%` }} />
            </div>
            <div className="text-xs muted flex gap-2">
              {a.weak && (
                <span className="font-medium text-amber-800 dark:text-amber-300">✦ {t('interview.weak')}</span>
              )}
              {a.pending > 0 && <span>{t('interview.pendingN', { n: a.pending })}</span>}
            </div>
          </motion.li>
        ))}
      </ul>
    </section>
  )
}

export function Session({ onAnswered }: { onAnswered: () => void }) {
  const { t, settings, lang } = useApp()
  const [qs, setQs] = useState<Question[] | null>(null)
  const [i, setI] = useState(0)
  const [text, setText] = useState('')
  const [secret, setSecret] = useState(false)
  const [answered, setAnswered] = useState(0)
  const [busy, setBusy] = useState(false)
  const [mouth, setMouthOpen] = useState(0)
  const [viseme, setViseme] = useState<Viseme>('closed')
  const setMouth = useCallback((v: number, vz?: Viseme) => {
    setMouthOpen(v)
    setViseme(vz ?? 'open')
  }, [])
  const [speaking, setSpeaking] = useState(false)
  const [error, setError] = useState('')
  const voice = !!settings?.voice_replies && ttsSupported()
  const q = qs?.[i]

  useEffect(() => {
    if (!q || !voice) return
    setSpeaking(true)
    speak(
      q.text,
      lang,
      setMouth,
      () => {
        setSpeaking(false)
        setMouth(0)
      },
      settings?.tts_engine,
    )
    return () => stopSpeaking()
  }, [q, voice, lang, setMouth, settings?.tts_engine])

  async function start() {
    setBusy(true)
    setError('')
    try {
      const r = await api.post<{ questions: Question[] }>('/api/interview/start')
      setQs(r.questions)
      setI(0)
      setAnswered(0)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function next(action: 'answer' | 'skip', e?: FormEvent) {
    e?.preventDefault()
    if (!q || busy || (action === 'answer' && !text.trim())) return
    setBusy(true)
    setError('')
    try {
      if (action === 'answer') {
        const r = await api.post<{ follow_up?: Question | null }>(`/api/interview/questions/${q.id}/answer`, {
          text,
          kind: 'reflection',
          sensitivity: secret ? 'secret' : 'normal',
        })
        // Short answer: the twin goes one level deeper right away (Phase 4 spec 3.5).
        const fu = r?.follow_up
        if (fu) setQs((list) => (list ? [...list.slice(0, i + 1), fu, ...list.slice(i + 1)] : list))
        setAnswered((n) => n + 1)
        onAnswered()
      } else await api.post(`/api/interview/questions/${q.id}/skip`)
      setText('')
      setSecret(false)
      setI((n) => n + 1)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const done = qs !== null && i >= qs.length
  const avatar = settings?.avatar
  return (
    <section className="card flex flex-col items-center gap-4" aria-label={t('interview.title')}>
      <Avatar
        state={busy ? 'thinking' : speaking ? 'speaking' : 'curious'}
        mouthOpen={mouth}
        viseme={viseme}
        color={avatar?.color}
        accent={avatar?.accent}
        shape={avatar?.shape}
        name={avatar?.name}
        size={140}
      />
      {!qs && (
        <>
          <p className="text-center max-w-md">{t('interview.intro')}</p>
          <button className="btn btn-primary" onClick={start} disabled={busy}>
            {t('interview.start')}
          </button>
        </>
      )}
      {q && (
        <form onSubmit={(e) => next('answer', e)} className="w-full max-w-xl space-y-3">
          <p className="text-xs muted text-center">{t('interview.progress', { n: i + 1, total: qs!.length })}</p>
          <p className="text-lg text-center" aria-live="polite">
            {q.text}
          </p>
          <label className="block">
            <span className="sr-only">{t('interview.answer')}</span>
            <textarea
              className="input min-h-32"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) next('answer')
              }}
              placeholder={t('interview.placeholder')}
              maxLength={20000}
              autoFocus
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <label className="text-sm flex items-center gap-2 mr-auto">
              <input type="checkbox" checked={secret} onChange={(e) => setSecret(e.target.checked)} />
              {t('interview.secret')}
            </label>
            <button type="button" className="btn" onClick={() => next('skip')} disabled={busy}>
              {t('interview.skip')}
            </button>
            <button className="btn btn-primary" disabled={busy || !text.trim()}>
              {t('interview.save')}
            </button>
          </div>
        </form>
      )}
      {done && (
        <div className="text-center space-y-3" role="status">
          <p>{qs!.length ? t('interview.done', { n: answered }) : t('interview.noneLeft')}</p>
          <button className="btn" onClick={start} disabled={busy}>
            {t('interview.again')}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-red-600 text-sm">
          {error}
        </p>
      )}
    </section>
  )
}
