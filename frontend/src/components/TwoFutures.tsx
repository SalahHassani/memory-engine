import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { Avatar } from './Avatar/Avatar'
import { OPTION_TINTS, type Decision, type Patterns, type TwoFuturesResult } from '../lib/decisions'

type SaveDraft = { chosen: string; reason: string; feeling: string; expectation: string; confidence: number }
const EMPTY_SAVE: SaveDraft = { chosen: '', reason: '', feeling: '', expectation: '', confidence: 50 }

/** Two Futures: one future self per option, a neutral summary, never a recommendation. */
export function TwoFutures() {
  const { t, settings } = useApp()
  const [question, setQuestion] = useState('')
  const [options, setOptions] = useState(['', ''])
  const [result, setResult] = useState<TwoFuturesResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [save, setSave] = useState<SaveDraft>(EMPTY_SAVE)
  const [saved, setSaved] = useState(false)
  const [journal, setJournal] = useState<Decision[]>([])
  const [patterns, setPatterns] = useState<Patterns | null>(null)

  const loadJournal = useCallback(async () => {
    const r = await api.get<{ decisions: Decision[]; patterns: Patterns }>('/api/decisions')
    setJournal(r.decisions)
    setPatterns(r.patterns)
  }, [])
  useEffect(() => {
    loadJournal().catch(() => {})
  }, [loadJournal])

  const filled = options.map((o) => o.trim()).filter(Boolean)

  async function imagine(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setSaved(false)
    try {
      const r = await api.post<TwoFuturesResult>('/api/decisions/two-futures', { question, options: filled })
      setResult(r)
      setSave(EMPTY_SAVE)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function saveDecision(e: FormEvent) {
    e.preventDefault()
    if (!result) return
    try {
      await api.post('/api/decisions', {
        question: result.question,
        options: result.options,
        futures: result.futures,
        ...save,
      })
      setSaved(true)
      await loadJournal()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const days = settings?.decision_followup_days ?? [30, 182]

  return (
    <div className="flex w-full max-w-4xl flex-col gap-4">
      <form onSubmit={imagine} className="card flex flex-col gap-2" aria-label={t('tf.title')}>
        <label className="flex flex-col gap-1">
          <span className="font-medium">{t('tf.question')}</span>
          <textarea
            className="input"
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={t('tf.questionPh')}
            maxLength={2000}
          />
        </label>
        {options.map((o, i) => (
          <label key={i} className="flex items-center gap-2">
            <span className="w-24 text-sm muted">{t('tf.option', { n: i + 1 })}</span>
            <input
              className="input flex-1"
              value={o}
              maxLength={300}
              onChange={(e) => setOptions(options.map((x, j) => (j === i ? e.target.value : x)))}
            />
          </label>
        ))}
        <div className="flex flex-wrap gap-2">
          {options.length < 3 && (
            <button type="button" className="btn" onClick={() => setOptions([...options, ''])}>
              + {t('tf.addOption')}
            </button>
          )}
          <button className="btn btn-primary" disabled={busy || !question.trim() || filled.length < 2}>
            {busy ? t('home.thinking') : t('tf.imagine')}
          </button>
        </div>
        <p className="muted text-xs">{t('tf.label')}</p>
        {error && (
          <p role="alert" className="text-danger-text">
            {error}
          </p>
        )}
      </form>

      {result && (
        <>
          <div className={`grid gap-3 ${result.futures.length === 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'}`}>
            {result.futures.map((f, i) => (
              <article key={i} className="card flex flex-col items-center gap-2" aria-label={f.option}>
                <Avatar
                  state="idle"
                  mouthOpen={0}
                  size={110}
                  color={OPTION_TINTS[i % OPTION_TINTS.length]}
                  future={5}
                  name={t('tf.futureSelf', { option: f.option })}
                />
                <h3 className="font-semibold">{f.option}</h3>
                <p className="text-xs muted">{t('tf.fiveYears')}</p>
                <dl className="flex w-full flex-col gap-1 text-sm">
                  <dt className="font-medium">{t('tf.wentWell')}</dt>
                  <dd>{f.went_well}</dd>
                  <dt className="font-medium">{t('tf.wasHard')}</dt>
                  <dd>{f.was_hard}</dd>
                  <dt className="font-medium">{t('tf.advice')}</dt>
                  <dd>{f.advice}</dd>
                </dl>
              </article>
            ))}
          </div>
          <section className="card text-sm" aria-label={t('tf.summary')}>
            <h3 className="font-semibold">{t('tf.summary')}</h3>
            {(['values', 'risks', 'find_out_first'] as const).map((k) =>
              result.summary[k].length ? (
                <div key={k} className="mt-2">
                  <strong>{t(`tf.${k}`)}</strong>
                  <ul className="list-disc pl-5">
                    {result.summary[k].map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </div>
              ) : null,
            )}
            <p className="mt-3 text-base font-medium">{result.gut_question}</p>
          </section>
          {saved ? (
            <p className="card" role="status">
              {t('tf.saved', { days: days.join(', ') })}
            </p>
          ) : (
            <form onSubmit={saveDecision} className="card flex flex-col gap-2 text-sm" aria-label={t('tf.save')}>
              <fieldset className="flex flex-wrap gap-3">
                <legend className="font-medium">{t('tf.chosen')}</legend>
                {result.options.map((o) => (
                  <label key={o} className="flex items-center gap-1">
                    <input
                      type="radio"
                      name="chosen"
                      checked={save.chosen === o}
                      onChange={() => setSave({ ...save, chosen: o })}
                    />
                    {o}
                  </label>
                ))}
                <label className="flex items-center gap-1">
                  <input
                    type="radio"
                    name="chosen"
                    checked={save.chosen === ''}
                    onChange={() => setSave({ ...save, chosen: '' })}
                  />
                  {t('tf.notYet')}
                </label>
              </fieldset>
              {(['reason', 'feeling', 'expectation'] as const).map((k) => (
                <label key={k} className="flex flex-col gap-1">
                  <span>{t(`tf.${k}`)}</span>
                  <input
                    className="input"
                    value={save[k]}
                    maxLength={2000}
                    onChange={(e) => setSave({ ...save, [k]: e.target.value })}
                  />
                </label>
              ))}
              <label className="flex items-center gap-2">
                <span>{t('tf.confidence')}</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={save.confidence}
                  onChange={(e) => setSave({ ...save, confidence: Number(e.target.value) })}
                />
                <span className="w-12">{save.confidence}%</span>
              </label>
              <button className="btn btn-primary self-start">{t('tf.save')}</button>
            </form>
          )}
        </>
      )}

      <section className="card text-sm" aria-label={t('tf.journal')}>
        <h3 className="font-semibold">{t('tf.journal')}</h3>
        {patterns &&
          (patterns.available ? (
            <p className="mt-1">
              {t(`tf.pattern.${patterns.tendency ?? 'balanced'}`, {
                conf: patterns.avg_confidence ?? '–',
                matched: patterns.avg_matched ?? '–',
              })}
            </p>
          ) : (
            <p className="muted mt-1">{t('tf.patternsLater', { n: patterns.checked, needed: patterns.needed })}</p>
          ))}
        {journal.length === 0 ? (
          <p className="muted mt-1">{t('tf.journalEmpty')}</p>
        ) : (
          <ul className="mt-2 flex flex-col gap-2">
            {journal.map((d) => (
              <li key={d.id} className="border-t pt-2">
                <div className="font-medium">{d.question}</div>
                <div className="muted">
                  {d.created_at.slice(0, 10)} · {d.chosen ? t('tf.youChose', { option: d.chosen }) : t('tf.notYet')}
                  {d.confidence != null && ` · ${d.confidence}%`}
                </div>
                {d.followups
                  .filter((f) => f.answered_at)
                  .map((f) => (
                    <p key={f.id} className="mt-1">
                      ↪ {f.outcome}
                    </p>
                  ))}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
