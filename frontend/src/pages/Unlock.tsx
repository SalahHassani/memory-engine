import { useState, type FormEvent } from 'react'
import { api, ApiError, setCsrf } from '../lib/api'
import { useApp, type Status } from '../lib/app'
import type { Lang } from '../lib/i18n'
import { Avatar } from '../components/Avatar/Avatar'
import { PassphraseMeter } from '../components/PassphraseMeter'
import { RecoveryKit } from '../components/RecoveryKit'

type SessionRes = Status & { api_key_error?: string | null }

export function Unlock() {
  const { status, t, onUnlocked, lang, setLang } = useApp()
  const firstRun = !status?.initialized
  const [pass, setPass] = useState('')
  const [pass2, setPass2] = useState('')
  const [understood, setUnderstood] = useState(false)
  const [apiKey, setApiKey] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [recovering, setRecovering] = useState(false)
  // After setup: offer the optional recovery kit before entering the app.
  const [afterSetup, setAfterSetup] = useState<{ res: SessionRes; pass: string } | null>(null)

  if (afterSetup) return <RecoveryOffer pass={afterSetup.pass} onFinish={() => onUnlocked(afterSetup.res)} />
  if (recovering) return <Recover onCancel={() => setRecovering(false)} />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    if (firstRun) {
      if (pass.length < 10) return setError(t('setup.tooShort'))
      if (pass !== pass2) return setError(t('setup.mismatch'))
    }
    setBusy(true)
    try {
      const res = firstRun
        ? await api.post<SessionRes>('/api/auth/setup', {
            passphrase: pass,
            language: lang,
            api_key: apiKey || null,
            user_name: name,
          })
        : await api.post<SessionRes>('/api/auth/unlock', { passphrase: pass })
      if (res.api_key_error) alertOnce(res.api_key_error)
      if (firstRun) {
        if (res.csrf) setCsrf(res.csrf)
        setAfterSetup({ res, pass })
      } else onUnlocked(res)
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? t('unlock.wrong') : (err as Error).message)
    } finally {
      setBusy(false)
      setPass('')
      setPass2('')
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <form onSubmit={submit} className="card w-full max-w-md space-y-4" aria-labelledby="unlock-title">
        <div className="flex justify-center">
          <Avatar state={busy ? 'thinking' : 'idle'} size={130} />
        </div>
        <h1 id="unlock-title" className="text-2xl font-semibold text-center">
          {firstRun ? t('setup.title') : t('unlock.title')}
        </h1>
        {firstRun && <p className="muted text-center">{t('setup.intro')}</p>}

        <label className="block space-y-1">
          <span className="text-sm">{firstRun ? t('setup.passphrase') : t('unlock.passphrase')}</span>
          <input
            className="input"
            type="password"
            autoComplete={firstRun ? 'new-password' : 'current-password'}
            value={pass}
            onChange={(e) => setPass(e.target.value)}
            autoFocus
            required
            aria-describedby={firstRun ? 'pass-strength' : undefined}
          />
        </label>
        {firstRun && <PassphraseMeter value={pass} id="pass-strength" />}

        {firstRun && (
          <>
            <label className="block space-y-1">
              <span className="text-sm">{t('setup.repeat')}</span>
              <input
                className="input"
                type="password"
                autoComplete="new-password"
                value={pass2}
                onChange={(e) => setPass2(e.target.value)}
                required
              />
            </label>
            <div
              role="note"
              className="rounded-xl border border-warn-300 bg-warn-50 text-warn-900 p-3 text-sm dark:bg-warn-950 dark:text-warn-100"
            >
              {t('setup.warning')}
            </div>
            <label className="flex gap-2 items-start text-sm">
              <input
                type="checkbox"
                checked={understood}
                onChange={(e) => setUnderstood(e.target.checked)}
                className="mt-1"
              />
              {t('setup.understand')}
            </label>
            <label className="block space-y-1">
              <span className="text-sm">{t('setup.name')}</span>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
            </label>
            <label className="block space-y-1">
              <span className="text-sm">{t('setup.apikey')}</span>
              <input
                className="input"
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="sk-ant-…"
              />
              <span className="text-xs muted">{t('setup.apikeyHint')}</span>
            </label>
            <label className="block space-y-1">
              <span className="text-sm">{t('setup.language')}</span>
              <select className="input" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
                <option value="en">English</option>
                <option value="de">Deutsch</option>
              </select>
            </label>
          </>
        )}

        {error && (
          <p role="alert" className="text-danger-text text-sm">
            {error}
          </p>
        )}
        <button className="btn btn-primary w-full justify-center" disabled={busy || (firstRun && !understood)}>
          {busy ? t('common.loading') : firstRun ? t('setup.button') : t('unlock.button')}
        </button>
        {!firstRun && status?.recovery_available && (
          <button type="button" className="underline text-sm w-full text-center" onClick={() => setRecovering(true)}>
            {t('recovery.forgot')}
          </button>
        )}
        {!firstRun && (
          <div className="flex justify-center gap-3 text-sm">
            <button type="button" className="underline" onClick={() => setLang('en')}>
              English
            </button>
            <button type="button" className="underline" onClick={() => setLang('de')}>
              Deutsch
            </button>
          </div>
        )}
      </form>
    </main>
  )
}

function RecoveryOffer({ pass, onFinish }: { pass: string; onFinish: () => void }) {
  const { t } = useApp()
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  async function create() {
    try {
      setCode((await api.post<{ code: string }>('/api/settings/recovery', { passphrase: pass })).code)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <section className="card w-full max-w-md space-y-4" aria-labelledby="recovery-title">
        <h1 id="recovery-title" className="text-2xl font-semibold">
          {t('recovery.offerTitle')}
        </h1>
        {code ? (
          <RecoveryKit code={code} onDone={onFinish} />
        ) : (
          <>
            <p className="muted">{t('recovery.offerText')}</p>
            {error && (
              <p role="alert" className="text-danger-text text-sm">
                {error}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" onClick={create} autoFocus>
                {t('recovery.create')}
              </button>
              <button className="btn" onClick={onFinish}>
                {t('recovery.skip')}
              </button>
            </div>
          </>
        )}
      </section>
    </main>
  )
}

function Recover({ onCancel }: { onCancel: () => void }) {
  const { t, onUnlocked } = useApp()
  const [code, setCode] = useState('')
  const [pass, setPass] = useState('')
  const [pass2, setPass2] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (pass.length < 10) return setError(t('setup.tooShort'))
    if (pass !== pass2) return setError(t('setup.mismatch'))
    setBusy(true)
    setError('')
    try {
      onUnlocked(await api.post<SessionRes>('/api/auth/recover', { code, new_passphrase: pass }))
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? t('recovery.wrong') : (err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <form onSubmit={submit} className="card w-full max-w-md space-y-4" aria-labelledby="recover-title">
        <h1 id="recover-title" className="text-2xl font-semibold">
          {t('recovery.forgotTitle')}
        </h1>
        <p className="muted text-sm">{t('recovery.forgotText')}</p>
        <label className="block space-y-1">
          <span className="text-sm">{t('recovery.code')}</span>
          <input
            className="input font-mono"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            autoFocus
            required
          />
        </label>
        <label className="block space-y-1">
          <span className="text-sm">{t('settings.newPassphrase')}</span>
          <input
            className="input"
            type="password"
            autoComplete="new-password"
            value={pass}
            onChange={(e) => setPass(e.target.value)}
            aria-describedby="recover-strength"
            required
          />
        </label>
        <PassphraseMeter value={pass} id="recover-strength" />
        <label className="block space-y-1">
          <span className="text-sm">{t('setup.repeat')}</span>
          <input
            className="input"
            type="password"
            autoComplete="new-password"
            value={pass2}
            onChange={(e) => setPass2(e.target.value)}
            required
          />
        </label>
        {error && (
          <p role="alert" className="text-danger-text text-sm">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <button className="btn btn-primary" disabled={busy}>
            {t('recovery.unlock')}
          </button>
          <button type="button" className="btn" onClick={onCancel}>
            {t('dataset.cancel')}
          </button>
        </div>
      </form>
    </main>
  )
}

function alertOnce(msg: string) {
  // Keyring problems are shown once; the key can be added later in Settings.
  console.warn(msg)
  sessionStorage.setItem('me.keyringWarning', msg)
}
