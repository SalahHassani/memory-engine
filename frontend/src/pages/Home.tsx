import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import {
  api,
  ApiError,
  type ChatMode,
  type ChatReply,
  type MemoryRef,
  type Mood,
  type Report,
  type Settings,
} from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { Recorder } from '../lib/recorder'
import { speak, stopSpeaking, ttsSupported, type Viseme } from '../lib/tts'
import { Avatar } from '../components/Avatar/Avatar'
import { milestoneReached, resolveState, type Activity } from '../components/Avatar/avatarState'
import { HelpCard } from '../components/HelpCard'
import { BackupReminder } from './SettingsSecurity'
import { ModeChips } from '../components/ModeChips'
import { AVAILABLE_MODES } from '../lib/modes'
import { MeNowDraft } from '../components/MeNowDraft'
import { TwoFutures } from '../components/TwoFutures'
import { DecisionFollowups } from '../components/DecisionFollowups'
import { DailyRhythm } from '../components/DailyRhythm'
import { TodayPanel } from '../components/TodayPanel'
import { ComingUp } from '../components/ComingUp'
import { GuardAlerts } from '../components/GuardAlerts'
import { Contradictions } from '../components/Contradictions'
import { postPartial, useHandsFree } from '../lib/handsFree'

type Turn = {
  role: 'user' | 'assistant'
  text: string
  memories?: MemoryRef[]
  offline?: boolean
  messageId?: number
  mode?: ChatMode
  sounds?: number | null
}
type Correction = NonNullable<ChatReply['correction']>
const KIND_ICON: Record<string, string> = { fact: '💡', entry: '📓', episode: '🗓️' }

export function Home() {
  const { t, settings, hasApiKey, lang, setSettings } = useApp()
  const [activity, setActivity] = useState<Activity>('idle')
  const [mood, setMood] = useState<Mood | null>(null)
  const [mouth, setMouthOpen] = useState(0)
  const [viseme, setViseme] = useState<Viseme>('closed')
  const setMouth = useCallback((v: number, vz?: Viseme) => {
    setMouthOpen(v)
    setViseme(vz ?? 'open')
  }, [])
  const [input, setInput] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [conv, setConv] = useState<number | null>(null)
  const [help, setHelp] = useState<ChatReply['help']>(null)
  const [error, setError] = useState('')
  const [maturity, setMaturity] = useState(0)
  const [milestone, setMilestone] = useState<number | null>(null)
  const [gotIt, setGotIt] = useState(false)

  // The avatar reacts when something is captured ("Got it.") and is proud at data milestones.
  useEffect(() => {
    let timer = 0
    const flash = () => {
      setGotIt(true)
      window.clearTimeout(timer)
      timer = window.setTimeout(() => setGotIt(false), 2500)
    }
    window.addEventListener('me:captured', flash)
    window.addEventListener('me:milestone', flash)
    return () => {
      window.removeEventListener('me:captured', flash)
      window.removeEventListener('me:milestone', flash)
      window.clearTimeout(timer)
    }
  }, [])
  const [source, setSource] = useState<MemoryRef | null>(null)
  const [correction, setCorrection] = useState<Correction | null>(null)
  const [corrected, setCorrected] = useState('')
  const [years, setYears] = useState<number>(settings?.future_years ?? 10)
  const [mode, setModeState] = useState<ChatMode>(() => {
    const saved = localStorage.getItem('me.mode') as ChatMode | null // UI preference only
    return saved && AVAILABLE_MODES.has(saved) ? saved : 'companion'
  })
  const recorder = useRef(new Recorder())
  const holding = useRef(false)
  const captionTimer = useRef<number | undefined>(undefined)
  const [live, setLive] = useState('')
  const [handsFree, setHandsFree] = useState(false)
  const [vadReady, setVadReady] = useState(false)
  useEffect(() => {
    api
      .get<{ vad: boolean }>('/api/stt/status')
      .then((r) => setVadReady(!!r?.vad))
      .catch(() => {})
  }, [])
  const avatar = settings?.avatar
  const voiceOn = !!settings?.voice_replies && ttsSupported()

  useEffect(() => {
    api
      .get<Report>('/api/daily/today')
      .then((r) => {
        const score = r.twin_score?.score ?? 0
        setMaturity(score)
        // Celebrate a Twin Score milestone once (25/50/75/100); the last seen score is a UI hint only.
        const prev = Number(localStorage.getItem('me.lastTwinScore') ?? score)
        localStorage.setItem('me.lastTwinScore', String(score))
        const hit = milestoneReached(prev, score)
        if (hit) {
          setMilestone(hit)
          window.setTimeout(() => setMilestone(null), 6000)
        }
      })
      .catch(() => {})
    return () => stopSpeaking()
  }, [])

  const handleReply = useCallback(
    (r: ChatReply) => {
      setConv(r.conversation_id)
      setTurns((ts) => [
        ...ts,
        ...(r.transcript ? [{ role: 'user' as const, text: r.transcript }] : []),
        {
          role: 'assistant',
          text: r.reply,
          memories: r.used_memories,
          offline: r.offline,
          messageId: r.message_id,
          mode: r.mode,
          sounds: r.sounds_like_you,
        },
      ])
      setCorrection(r.correction ?? null)
      setCorrected('')
      setMood(r.mood)
      setHelp(r.help)
      if (voiceOn) {
        setActivity('speaking')
        speak(r.reply, lang, setMouth, () => setActivity('idle'), settings?.tts_engine)
      } else setActivity('idle')
    },
    [voiceOn, lang, setMouth, settings?.tts_engine],
  )

  const fail = useCallback(
    (err: unknown) => {
      setActivity('idle')
      setMood('concerned')
      setError(err instanceof ApiError && err.status === 428 ? t('home.noKey') : (err as Error).message)
    },
    [t],
  )

  async function send(e?: FormEvent) {
    e?.preventDefault()
    const msg = input.trim()
    if (!msg || activity === 'thinking') return
    setError('')
    setInput('')
    stopSpeaking()
    setTurns((ts) => [...ts, { role: 'user', text: msg }])
    setActivity('thinking')
    try {
      handleReply(
        await api.post<ChatReply>('/api/chat', {
          message: msg,
          conversation_id: conv,
          mode,
          ...(mode === 'future_me' ? { future_years: years } : {}),
        }),
      )
    } catch (err) {
      fail(err)
    }
  }

  const startTalk = useCallback(async () => {
    if (holding.current || !Recorder.supported()) return
    holding.current = true
    stopSpeaking()
    setError('')
    try {
      await recorder.current.start()
      setActivity('listening')
      // Live captions while holding: the recording so far, transcribed locally about once a second.
      captionTimer.current = window.setInterval(async () => {
        const blob = recorder.current.snapshot()
        if (blob.size < 2000) return
        try {
          setLive((await postPartial(blob)).text)
        } catch {
          /* captions are optional */
        }
      }, 1000)
    } catch {
      holding.current = false
      setError(t('home.micDenied'))
    }
  }, [t])

  const sendAudio = useCallback(
    async (blob: Blob) => {
      setActivity('thinking')
      const fd = new FormData()
      fd.append('audio', blob, 'talk.webm')
      try {
        const q = new URLSearchParams({ mode })
        if (mode === 'future_me') q.set('future_years', String(years))
        if (conv) q.set('conversation_id', String(conv))
        handleReply(await api.post<ChatReply>(`/api/chat/voice?${q}`, fd))
      } catch (err) {
        fail(err)
      } finally {
        setLive('')
      }
    },
    [conv, mode, years, handleReply, fail],
  )

  const endTalk = useCallback(async () => {
    if (!holding.current) return
    holding.current = false
    window.clearInterval(captionTimer.current)
    const blob = await recorder.current.stop()
    if (blob.size < 2000) {
      setLive('')
      return setActivity('idle')
    }
    await sendAudio(blob)
  }, [sendAudio])

  // Hands-free: local captions + Silero VAD end-of-speech; "Stop"/"Halt" interrupts the twin.
  useHandsFree({
    enabled: handsFree,
    phase: !handsFree ? null : activity === 'idle' ? 'listen' : activity === 'speaking' ? 'barge' : null,
    onLive: setLive,
    onUtterance: (blob) => sendAudio(blob),
    onStopWord: () => {
      stopSpeaking()
      setActivity('idle')
    },
    onTimeout: () => {
      setHandsFree(false)
      setLive('')
    },
  })

  // A new mode starts a fresh conversation (the server does the same).
  const setMode = useCallback(
    (m: ChatMode) => {
      if (m === mode) return
      stopSpeaking()
      setTurns([])
      setConv(null)
      setCorrection(null)
      setHelp(null)
      setMood(null)
      setModeState(m)
      localStorage.setItem('me.mode', m)
    },
    [mode],
  )

  // Space bar push-to-talk when not typing in a field.
  useEffect(() => {
    const typing = (el: EventTarget | null) =>
      el instanceof HTMLElement && /INPUT|TEXTAREA|SELECT|BUTTON/.test(el.tagName)
    const down = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !e.repeat && !typing(e.target)) {
        e.preventDefault()
        startTalk()
      }
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !typing(e.target)) {
        e.preventDefault()
        endTalk()
      }
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [startTalk, endTalk])

  // Years ahead for Future Me: a new number starts a fresh conversation, saved as the default.
  async function changeYears(n: number) {
    setYears(n)
    setConv(null)
    setTurns([])
    try {
      setSettings(await api.patch<Settings>('/api/settings', { future_years: n }))
    } catch {
      /* keeps working with the local value */
    }
  }

  async function toggleVoice() {
    if (!settings) return
    const s = await api.patch<Settings>('/api/settings', { voice_replies: !settings.voice_replies })
    setSettings(s)
  }

  async function applyCorrection() {
    if (!correction) return
    try {
      await api.patch(`/api/facts/${correction.fact_id}`, { object: correction.new_object })
      setCorrected(t('home.correctionDone'))
      setCorrection(null)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const last = [...turns].reverse().find((x) => x.role === 'assistant')
  const placeholder =
    mode === 'me_now' ? t('meNow.placeholder') : mode === 'future_me' ? t('future.placeholder') : t('home.placeholder')
  const state =
    gotIt && activity === 'idle'
      ? 'happy'
      : resolveState(activity, mood, { typing: !!input.trim(), hour: new Date().getHours() })

  if (mode === 'two_futures') {
    return (
      <section className="flex flex-col items-center gap-4 py-4" aria-label={t('tf.title')}>
        <ModeChips mode={mode} onChange={setMode} />
        <TwoFutures />
      </section>
    )
  }

  return (
    <section className="flex flex-col items-center gap-4 py-4" aria-label={avatar?.name}>
      <h1 className="sr-only">{t('nav.home')}</h1>
      <GuardAlerts mode="home" />
      <TodayPanel />
      <ComingUp />
      <Contradictions />
      <BackupReminder />
      <DecisionFollowups />
      <DailyRhythm />
      <div className="flex flex-wrap items-center justify-center gap-3 text-sm">
        <ModeChips mode={mode} onChange={setMode} />
        <span className="chip" title={t('home.growth')}>
          🌱 {t('home.growth')} {maturity}/100
        </span>
        {vadReady && Recorder.supported() && (
          <button
            className="chip"
            onClick={() => {
              stopSpeaking()
              setHandsFree(!handsFree)
            }}
            aria-pressed={handsFree}
            title={t('handsFree.hint')}
          >
            🎙️ {handsFree ? t('handsFree.on') : t('handsFree.off')}
          </button>
        )}
        {ttsSupported() && (
          <button className="chip" onClick={toggleVoice} aria-pressed={voiceOn}>
            {voiceOn ? '🔊 ' + t('home.voiceOn') : '🔇 ' + t('home.voiceOff')}
          </button>
        )}
      </div>

      <Avatar
        state={state}
        mouthOpen={mouth}
        viseme={viseme}
        color={avatar?.color}
        accent={avatar?.accent}
        shape={avatar?.shape}
        maturity={maturity}
        milestone={milestone}
        name={avatar?.name}
        future={mode === 'future_me' ? years : 0}
        label={
          t('avatar.label', { name: avatar?.name ?? 'Doppel', state: t(`avatar.state.${state}` as Key) }) +
          (mode === 'future_me' ? t('avatar.future', { n: years }) : '')
        }
      />
      {gotIt && (
        <p className="chip" role="status">
          ✓ {t('avatar.gotIt')}
        </p>
      )}
      {milestone !== null && (
        <p className="chip" role="status">
          🎉 {t('home.milestone', { n: milestone })}
        </p>
      )}
      {mode === 'future_me' && (
        <div className="flex flex-col items-center gap-1 text-sm">
          <label className="flex items-center gap-2">
            <span className="muted">{t('future.years')}</span>
            <input
              type="range"
              min={1}
              max={30}
              value={years}
              onChange={(e) => setYears(Number(e.target.value))}
              onMouseUp={(e) => changeYears(Number((e.target as HTMLInputElement).value))}
              onKeyUp={(e) => changeYears(Number((e.target as HTMLInputElement).value))}
              onTouchEnd={(e) => changeYears(Number((e.target as HTMLInputElement).value))}
              aria-valuetext={t('future.yearsValue', { n: years })}
            />
            <span className="w-16">{t('future.yearsValue', { n: years })}</span>
          </label>
          <p className="muted text-xs">{t('future.label')}</p>
        </div>
      )}

      {/* Captions for everything spoken */}
      <div className="min-h-16 max-w-xl text-center" aria-live="polite">
        {(activity === 'listening' || (handsFree && activity === 'idle')) && (
          <p className="muted">{live ? `“${live}”` : t('home.listening')}</p>
        )}
        {activity === 'thinking' && <p className="muted">{t('home.thinking')}</p>}
        {activity !== 'listening' && activity !== 'thinking' && !(handsFree && activity === 'idle') && (
          <p className="text-lg leading-relaxed">
            {last
              ? last.text
              : !hasApiKey
                ? t('home.noKey')
                : mode === 'me_now'
                  ? t('meNow.greeting')
                  : mode === 'future_me'
                    ? t('future.greeting', { n: years })
                    : settings?.user_name
                      ? t('home.greetingName', { name: settings.user_name })
                      : t('home.greeting')}
          </p>
        )}
        {last?.mode === 'me_now' && last.messageId && activity === 'idle' && (
          <MeNowDraft key={last.messageId} messageId={last.messageId} draft={last.text} sounds={last.sounds} />
        )}
        {last?.offline && activity === 'idle' && (
          <p className="mt-1">
            <span className="chip border-warn-400 text-warn-800 dark:text-warn-200" title={t('home.offlineHint')}>
              📴 {t('home.offline')}
            </span>
          </p>
        )}
        {last?.memories && last.memories.length > 0 && activity === 'idle' && (
          <div className="mt-2 flex flex-wrap gap-1 justify-center" aria-label={t('home.memoriesUsed')}>
            {last.memories.map((m) => (
              <button
                key={m.id}
                className="chip hover:bg-steel-950/5"
                onClick={() => setSource(m)}
                title={t('home.source')}
              >
                <span aria-hidden="true">{KIND_ICON[m.kind] ?? '📎'}</span> {m.text.slice(0, 40)}
                {m.text.length > 40 ? '…' : ''}
              </button>
            ))}
          </div>
        )}
      </div>

      {source && (
        <div className="card max-w-xl w-full text-sm" role="dialog" aria-label={t('home.source')}>
          <div className="flex justify-between">
            <strong>
              {t('home.source')} · {source.date}
            </strong>
            <button className="underline" onClick={() => setSource(null)}>
              {t('common.close')}
            </button>
          </div>
          <p className="mt-1 whitespace-pre-wrap">{source.text}</p>
          {source.source_entry_id && (
            <a className="underline text-xs" href="#/journal">
              → {t('nav.journal')} #{source.source_entry_id}
            </a>
          )}
        </div>
      )}
      {correction && (
        <div className="card max-w-xl w-full text-sm space-y-2" role="group" aria-labelledby="correction-title">
          <p id="correction-title" className="font-medium">
            {t('home.correctionTitle')}
          </p>
          <p>
            <s className="muted">{correction.old}</s> → <strong>{correction.new}</strong>
          </p>
          <div className="flex gap-2">
            <button className="btn !py-1" onClick={applyCorrection}>
              {t('home.correctionYes')}
            </button>
            <button className="btn !py-1" onClick={() => setCorrection(null)}>
              {t('home.correctionNo')}
            </button>
          </div>
        </div>
      )}
      {corrected && (
        <p role="status" className="text-sm">
          {corrected}
        </p>
      )}
      {help && <HelpCard help={help} />}
      {error && (
        <p role="alert" className="text-danger-text text-sm">
          {error}
        </p>
      )}

      <form onSubmit={send} className="w-full max-w-xl flex gap-2">
        <label className="sr-only" htmlFor="chat-input">
          {placeholder}
        </label>
        <input
          id="chat-input"
          className="input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={placeholder}
          autoComplete="off"
          maxLength={20000}
        />
        <button className="btn btn-primary" disabled={!input.trim() || activity === 'thinking'}>
          {t('home.send')}
        </button>
      </form>
      <button
        className={`btn !rounded-full !px-6 !py-3 ${activity === 'listening' ? 'ring-4 ring-accent-300' : ''}`}
        onPointerDown={startTalk}
        onPointerUp={endTalk}
        onPointerLeave={endTalk}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.repeat) startTalk()
        }}
        onKeyUp={(e) => {
          if (e.key === 'Enter') endTalk()
        }}
        aria-label={t('home.hold')}
        disabled={!Recorder.supported()}
      >
        🎙️ {t('home.hold')}
      </button>
      <p className="text-xs muted">{t('home.holdHint')}</p>

      {turns.length > 1 && (
        <details className="w-full max-w-xl text-sm">
          <summary className="cursor-pointer muted">{t('home.transcript')}</summary>
          <ol className="mt-2 space-y-2">
            {turns.map((x, i) => (
              <li key={i} className={x.role === 'user' ? 'text-right' : ''}>
                <span
                  className={`inline-block rounded-2xl px-3 py-2 ${x.role === 'user' ? 'bg-accent-100 dark:bg-accent-900' : 'bg-[var(--color-card)] border border-[var(--color-line)]'}`}
                >
                  {x.text}
                </span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  )
}
