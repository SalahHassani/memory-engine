import { useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import { useApp, type Status } from '../lib/app'
import type { Lang } from '../lib/i18n'
import { Avatar } from '../components/Avatar/Avatar'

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
      onUnlocked(res)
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
          />
        </label>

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
              className="rounded-xl border border-amber-300 bg-amber-50 text-amber-900 p-3 text-sm dark:bg-amber-950 dark:text-amber-100"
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
          <p role="alert" className="text-red-600 text-sm">
            {error}
          </p>
        )}
        <button className="btn btn-primary w-full justify-center" disabled={busy || (firstRun && !understood)}>
          {busy ? t('common.loading') : firstRun ? t('setup.button') : t('unlock.button')}
        </button>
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

function alertOnce(msg: string) {
  // Keyring problems are shown once; the key can be added later in Settings.
  console.warn(msg)
  sessionStorage.setItem('me.keyringWarning', msg)
}
