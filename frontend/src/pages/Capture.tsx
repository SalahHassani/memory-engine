import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../lib/api'
import { useApp } from '../lib/app'
import { Recorder } from '../lib/recorder'

type Result = { ok: boolean; id: string; locked: boolean }
type Phase = 'idle' | 'recording' | 'saving' | 'saved' | 'error'

const CLOSE_AFTER_MS = 900

/** The tiny quick-capture window (Phase 4 spec 2.1), opened by the global hotkey at
 * /capture. Works while the app is locked: it only writes into the sealed inbox. */
export function Capture({ close = () => window.close() }: { close?: () => void }) {
  const { t } = useApp()
  const [text, setText] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')
  const rec = useRef<Recorder | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    document.title = t('capture.title')
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [t, close])

  const done = (r: Result) => {
    setPhase('saved')
    setMessage(r.locked ? t('capture.savedLocked') : t('capture.saved'))
    setText('')
    setPhoto(null)
    window.setTimeout(close, r.locked ? CLOSE_AFTER_MS * 2 : CLOSE_AFTER_MS)
  }
  const fail = (e: unknown) => {
    setPhase('error')
    if (e instanceof ApiError && e.status === 429) setMessage(t('capture.errRate'))
    else if (e instanceof ApiError && e.status === 413) setMessage(t('capture.errSize'))
    else if (e instanceof ApiError && e.status === 409) setMessage(t('capture.errSetup'))
    else if (e instanceof ApiError) setMessage(e.message)
    else setMessage(t('capture.errOffline'))
  }

  const save = async () => {
    if (phase === 'saving' || (!text.trim() && !photo)) return
    setPhase('saving')
    try {
      if (photo) {
        const fd = new FormData()
        fd.append('kind', 'photo')
        fd.append('source', 'hotkey')
        fd.append('text', text.trim())
        fd.append('file', photo, 'photo')
        done(await api.post<Result>('/api/capture', fd))
      } else {
        done(await api.post<Result>('/api/capture', { text: text.trim(), source: 'hotkey' }))
      }
    } catch (e) {
      fail(e)
    }
  }

  const startTalk = async () => {
    if (!Recorder.supported() || phase === 'recording') return
    try {
      rec.current = new Recorder()
      await rec.current.start()
      setPhase('recording')
    } catch {
      setPhase('error')
      setMessage(t('capture.errMic'))
    }
  }
  const stopTalk = async () => {
    if (!rec.current?.recording) return
    const blob = await rec.current.stop()
    rec.current = null
    if (!blob.size) return setPhase('idle')
    setPhase('saving')
    const fd = new FormData()
    fd.append('kind', 'voice')
    fd.append('source', 'hotkey')
    fd.append('file', blob, 'voice')
    try {
      done(await api.post<Result>('/api/capture', fd))
    } catch (e) {
      fail(e)
    }
  }

  return (
    <main className="p-3 flex flex-col gap-2 h-screen" aria-label={t('capture.title')}>
      <label htmlFor="capture-text" className="sr-only">
        {t('capture.placeholder')}
      </label>
      <textarea
        id="capture-text"
        autoFocus
        className="input flex-1 resize-none"
        placeholder={t('capture.placeholder')}
        value={text}
        disabled={phase === 'saving' || phase === 'recording'}
        onChange={(e) => {
          setText(e.target.value)
          if (phase === 'error' || phase === 'saved') setPhase('idle')
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            save()
          }
        }}
      />
      <div className="flex items-center gap-2">
        <button
          type="button"
          className={`btn ${phase === 'recording' ? 'bg-danger-600 text-white' : ''}`}
          aria-pressed={phase === 'recording'}
          disabled={!Recorder.supported() || phase === 'saving'}
          onPointerDown={startTalk}
          onPointerUp={stopTalk}
          onPointerLeave={stopTalk}
          onKeyDown={(e) => e.key === ' ' && !e.repeat && startTalk()}
          onKeyUp={(e) => e.key === ' ' && stopTalk()}
        >
          🎙 {phase === 'recording' ? t('capture.release') : t('capture.hold')}
        </button>
        <button type="button" className="btn" onClick={() => fileInput.current?.click()}>
          📷 {photo ? t('capture.photoAttached') : t('capture.photo')}
        </button>
        <input
          ref={fileInput}
          type="file"
          accept="image/*"
          className="hidden"
          aria-label={t('capture.photo')}
          onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
        />
        <span className="flex-1 text-sm" role="status" aria-live="polite">
          {phase === 'saving' ? t('capture.saving') : message}
        </span>
        <button
          type="button"
          className="btn btn-primary"
          onClick={save}
          disabled={phase === 'saving' || (!text.trim() && !photo)}
        >
          {t('capture.save')}
        </button>
      </div>
      <p className="muted text-xs">{t('capture.hint')}</p>
    </main>
  )
}
