import { useEffect, useRef, useState } from 'react'
import { api, type Settings } from '../lib/api'
import { useApp } from '../lib/app'
import type { Lang } from '../lib/i18n'
import { Recorder } from '../lib/recorder'
import type { CardAnswer, OpinionCard } from '../lib/collect'
import { DailyQuestion } from '../components/DailyQuestion'

const COLORS = ['#7c9cff', '#5bbf9a', '#f2a65a', '#e57fa8', '#a08cf0']
const SHAPES = ['blob', 'round', 'tall'] as const
const STEPS = 5

/** A 3-minute guided first session (Phase 4 spec 6): name, avatar look, language, first
 *  voice note, 5 opinion cards, first Daily Question. Every step can be skipped. */
export function Onboarding({ onDone }: { onDone: () => void }) {
  const { t, lang, setLang, settings, setSettings } = useApp()
  const [step, setStep] = useState(0)
  const [learned, setLearned] = useState(0)
  const [name, setName] = useState(settings?.user_name ?? '')
  const [color, setColor] = useState(settings?.avatar?.color ?? COLORS[0])
  const [shape, setShape] = useState<(typeof SHAPES)[number]>(settings?.avatar?.shape ?? 'blob')
  const [note, setNote] = useState('')
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState('')
  const [cards, setCards] = useState<OpinionCard[]>([])
  const [cardIdx, setCardIdx] = useState(0)
  const rec = useRef(new Recorder())
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => heading.current?.focus(), [step])
  useEffect(() => {
    if (step !== 2 || cards.length) return
    api
      .get<{ cards: OpinionCard[] }>('/api/opinions/deck')
      .then((r) => setCards(r.cards.slice(0, 5)))
      .catch(() => setStep(3))
  }, [step, cards.length])

  const next = () => {
    setError('')
    setStep((s) => s + 1)
  }

  async function finish() {
    const s = await api.patch<Settings>('/api/settings', { onboarding_done: true }).catch(() => null)
    if (s) setSettings(s)
    onDone()
  }

  async function saveProfile() {
    const avatar = { ...(settings?.avatar ?? { name: 'Doppel', accent: '#ffb4a2' }), color, shape }
    try {
      const s = await api.patch<Settings>('/api/settings', {
        user_name: name.trim() || undefined,
        language: lang,
        avatar,
      })
      setSettings(s)
      next()
    } catch (e) {
      setError((e as Error).message)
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
    const fd = new FormData()
    fd.append('audio', await rec.current.stop(), 'note.webm')
    try {
      await api.post('/api/entries/voice', fd)
      setLearned((n) => n + 1)
      next()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function saveNote() {
    if (!note.trim()) return
    try {
      await api.post('/api/entries', { text: note.trim(), kind: 'text', sensitivity: 'normal' })
      setLearned((n) => n + 1)
      next()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function answer(card: OpinionCard, a: CardAnswer) {
    await api.post(`/api/opinions/cards/${card.id}/answer`, { answer: a, why: null }).catch(() => {})
    if (a !== 'skip') setLearned((n) => n + 1)
    if (cardIdx + 1 >= cards.length) next()
    else setCardIdx((i) => i + 1)
  }

  const card = cards[cardIdx]
  return (
    <div className="min-h-screen flex items-start justify-center p-4 pt-[8vh]">
      <section className="card w-full max-w-lg space-y-4" aria-labelledby="onb-title">
        <div className="flex items-center gap-2 text-xs muted">
          <span>{t('onb.step', { n: Math.min(step + 1, STEPS), of: STEPS })}</span>
          <div className="flex-1 h-1.5 rounded-full bg-[var(--color-line)]" aria-hidden>
            <div className="h-full rounded-full bg-accent-500" style={{ width: `${(step / STEPS) * 100}%` }} />
          </div>
          {step < STEPS && (
            <button className="underline" onClick={finish}>
              {t('onb.skipAll')}
            </button>
          )}
        </div>

        {step === 0 && (
          <>
            <h1 id="onb-title" ref={heading} tabIndex={-1} className="text-xl font-semibold">
              {t('onb.welcome')}
            </h1>
            <p className="muted text-sm">{t('onb.welcomeHint')}</p>
            <label className="block text-sm">
              {t('onb.name')}
              <input className="input mt-1" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
            </label>
            <fieldset className="text-sm">
              <legend>{t('onb.language')}</legend>
              <div className="flex gap-2 mt-1">
                {(['en', 'de'] as Lang[]).map((l) => (
                  <button
                    key={l}
                    type="button"
                    aria-pressed={lang === l}
                    className={`btn ${lang === l ? 'btn-primary' : ''}`}
                    onClick={() => setLang(l)}
                  >
                    {l === 'en' ? 'English' : 'Deutsch'}
                  </button>
                ))}
              </div>
            </fieldset>
            <fieldset className="text-sm">
              <legend>{t('onb.look')}</legend>
              <div className="flex flex-wrap gap-2 mt-1 items-center">
                {COLORS.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-label={t('onb.color', { c })}
                    aria-pressed={color === c}
                    className={`w-8 h-8 rounded-full border-2 ${color === c ? 'border-[var(--color-ink)]' : 'border-transparent'}`}
                    style={{ background: c }}
                    onClick={() => setColor(c)}
                  />
                ))}
                {SHAPES.map((s) => (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={shape === s}
                    className={`btn text-sm ${shape === s ? 'btn-primary' : ''}`}
                    onClick={() => setShape(s)}
                  >
                    {t(`onb.shape.${s}`)}
                  </button>
                ))}
              </div>
            </fieldset>
            <button className="btn btn-primary" onClick={saveProfile}>
              {t('onb.next')}
            </button>
          </>
        )}

        {step === 1 && (
          <>
            <h1 id="onb-title" ref={heading} tabIndex={-1} className="text-xl font-semibold">
              {t('onb.voiceTitle')}
            </h1>
            <p className="muted text-sm">{t('onb.voiceHint')}</p>
            {Recorder.supported() && (
              <button
                className={`btn ${recording ? 'btn-primary' : ''}`}
                onClick={toggleRecord}
                aria-pressed={recording}
              >
                {recording ? `⏹ ${t('onb.stop')}` : `🎙️ ${t('onb.record')}`}
              </button>
            )}
            <label className="block text-sm">
              {t('onb.orType')}
              <textarea className="input mt-1" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div className="flex gap-2">
              <button className="btn btn-primary" disabled={!note.trim()} onClick={saveNote}>
                {t('onb.save')}
              </button>
              <button className="btn" onClick={next}>
                {t('onb.skip')}
              </button>
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <h1 id="onb-title" ref={heading} tabIndex={-1} className="text-xl font-semibold">
              {t('onb.cardsTitle', { n: Math.min(cardIdx + 1, Math.max(cards.length, 1)), of: cards.length || 5 })}
            </h1>
            {card ? (
              <>
                <p className="text-lg font-medium">{card.text}</p>
                <div className="grid grid-cols-2 gap-2">
                  {(card.kind === 'statement'
                    ? ([
                        ['disagree', `👎 ${t('op.disagree')}`],
                        ['agree', `👍 ${t('op.agree')}`],
                      ] as const)
                    : ([
                        ['a', card.option_a ?? 'A'],
                        ['b', card.option_b ?? 'B'],
                      ] as const)
                  ).map(([a, label]) => (
                    <button key={a} className="btn py-3" onClick={() => answer(card, a)}>
                      {label}
                    </button>
                  ))}
                </div>
                <button className="btn text-sm" onClick={() => answer(card, 'skip')}>
                  {t('onb.skip')}
                </button>
              </>
            ) : (
              <p className="muted">{t('common.loading')}</p>
            )}
          </>
        )}

        {step === 3 && (
          <>
            <h1 id="onb-title" ref={heading} tabIndex={-1} className="text-xl font-semibold">
              {t('onb.dqTitle')}
            </h1>
            <DailyQuestion
              onAnswered={() => {
                setLearned((n) => n + 1)
                next()
              }}
            />
            <button className="btn" onClick={next}>
              {t('onb.skip')}
            </button>
          </>
        )}

        {step >= 4 && (
          <>
            <h1 id="onb-title" ref={heading} tabIndex={-1} className="text-xl font-semibold">
              {learned > 0 ? t('onb.learned', { n: learned }) : t('onb.learnedNone')}
            </h1>
            <p className="muted text-sm">{t('onb.doneHint')}</p>
            <button className="btn btn-primary" onClick={finish}>
              {t('onb.toHome')}
            </button>
          </>
        )}

        {error && (
          <p role="alert" className="text-sm text-danger-text">
            {error}
          </p>
        )}
      </section>
    </div>
  )
}
