import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError, type ChatReply, type MemoryRef, type Mood, type Report, type Settings } from '../lib/api'
import { useApp } from '../lib/app'
import { Recorder } from '../lib/recorder'
import { speak, stopSpeaking, ttsSupported } from '../lib/tts'
import { Avatar } from '../components/Avatar/Avatar'
import { resolveState, type Activity } from '../components/Avatar/avatarState'
import { HelpCard } from '../components/HelpCard'
import { BackupReminder } from './SettingsSecurity'

type Turn = { role: 'user' | 'assistant'; text: string; memories?: MemoryRef[]; offline?: boolean }
type Correction = NonNullable<ChatReply['correction']>
const KIND_ICON: Record<string, string> = { fact: '💡', entry: '📓', episode: '🗓️' }

export function Home() {
  const { t, settings, hasApiKey, lang, setSettings } = useApp()
  const [activity, setActivity] = useState<Activity>('idle')
  const [mood, setMood] = useState<Mood | null>(null)
  const [mouth, setMouth] = useState(0)
  const [input, setInput] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [conv, setConv] = useState<number | null>(null)
  const [help, setHelp] = useState<ChatReply['help']>(null)
  const [error, setError] = useState('')
  const [maturity, setMaturity] = useState(0)
  const [source, setSource] = useState<MemoryRef | null>(null)
  const [correction, setCorrection] = useState<Correction | null>(null)
  const [corrected, setCorrected] = useState('')
  const recorder = useRef(new Recorder())
  const holding = useRef(false)
  const avatar = settings?.avatar
  const voiceOn = !!settings?.voice_replies && ttsSupported()

  useEffect(() => {
    api
      .get<Report>('/api/daily/today')
      .then((r) => setMaturity(r.twin_score?.score ?? 0))
      .catch(() => {})
    return () => stopSpeaking()
  }, [])

  const handleReply = useCallback(
    (r: ChatReply) => {
      setConv(r.conversation_id)
      setTurns((ts) => [
        ...ts,
        ...(r.transcript ? [{ role: 'user' as const, text: r.transcript }] : []),
        { role: 'assistant', text: r.reply, memories: r.used_memories, offline: r.offline },
      ])
      setCorrection(r.correction ?? null)
      setCorrected('')
      setMood(r.mood)
      setHelp(r.help)
      if (voiceOn) {
        setActivity('speaking')
        speak(r.reply, lang, setMouth, () => setActivity('idle'))
      } else setActivity('idle')
    },
    [voiceOn, lang],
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
      handleReply(await api.post<ChatReply>('/api/chat', { message: msg, conversation_id: conv }))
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
    } catch {
      holding.current = false
      setError(t('home.micDenied'))
    }
  }, [t])

  const endTalk = useCallback(async () => {
    if (!holding.current) return
    holding.current = false
    const blob = await recorder.current.stop()
    if (blob.size < 2000) return setActivity('idle')
    setActivity('thinking')
    const fd = new FormData()
    fd.append('audio', blob, 'talk.webm')
    try {
      handleReply(await api.post<ChatReply>(`/api/chat/voice${conv ? `?conversation_id=${conv}` : ''}`, fd))
    } catch (err) {
      fail(err)
    }
  }, [conv, handleReply, fail])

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
  const state = resolveState(activity, mood)

  return (
    <section className="flex flex-col items-center gap-4 py-4" aria-label={avatar?.name}>
      <BackupReminder />
      <div className="flex items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="muted">{t('home.mode')}</span>
          <select className="input !w-auto !py-1" value="companion" onChange={() => {}}>
            <option value="companion">{t('home.companion')}</option>
            <option disabled>{t('home.futureSoon')}</option>
          </select>
        </label>
        <span className="chip" title={t('home.growth')}>
          🌱 {t('home.growth')} {maturity}/100
        </span>
        {ttsSupported() && (
          <button className="chip" onClick={toggleVoice} aria-pressed={voiceOn}>
            {voiceOn ? '🔊 ' + t('home.voiceOn') : '🔇 ' + t('home.voiceOff')}
          </button>
        )}
      </div>

      <Avatar
        state={state}
        mouthOpen={mouth}
        color={avatar?.color}
        accent={avatar?.accent}
        shape={avatar?.shape}
        maturity={maturity}
        name={avatar?.name}
      />

      {/* Captions for everything spoken */}
      <div className="min-h-16 max-w-xl text-center" aria-live="polite">
        {activity === 'listening' && <p className="muted">{t('home.listening')}</p>}
        {activity === 'thinking' && <p className="muted">{t('home.thinking')}</p>}
        {activity !== 'listening' && activity !== 'thinking' && (
          <p className="text-lg leading-relaxed">
            {last ? last.text : !hasApiKey ? t('home.noKey') : t('home.greeting')}
          </p>
        )}
        {last?.offline && activity === 'idle' && (
          <p className="mt-1">
            <span className="chip border-amber-400 text-amber-800 dark:text-amber-200" title={t('home.offlineHint')}>
              📴 {t('home.offline')}
            </span>
          </p>
        )}
        {last?.memories && last.memories.length > 0 && activity === 'idle' && (
          <div className="mt-2 flex flex-wrap gap-1 justify-center" aria-label={t('home.memoriesUsed')}>
            {last.memories.map((m) => (
              <button
                key={m.id}
                className="chip hover:bg-black/5"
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
            <button className="btn btn-primary !py-1" onClick={applyCorrection}>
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
        <p role="alert" className="text-red-600 text-sm">
          {error}
        </p>
      )}

      <form onSubmit={send} className="w-full max-w-xl flex gap-2">
        <label className="sr-only" htmlFor="chat-input">
          {t('home.placeholder')}
        </label>
        <input
          id="chat-input"
          className="input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={t('home.placeholder')}
          autoComplete="off"
          maxLength={20000}
        />
        <button className="btn btn-primary" disabled={!input.trim() || activity === 'thinking'}>
          {t('home.send')}
        </button>
      </form>
      <button
        className={`btn !rounded-full !px-6 !py-3 ${activity === 'listening' ? 'ring-4 ring-indigo-300' : ''}`}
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
                  className={`inline-block rounded-2xl px-3 py-2 ${x.role === 'user' ? 'bg-indigo-100 dark:bg-indigo-900' : 'bg-[var(--color-card)] border border-[var(--color-line)]'}`}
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
