import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import { useApp } from '../lib/app'
import { PassphraseMeter } from '../components/PassphraseMeter'
import { RecoveryKit } from '../components/RecoveryKit'

const errText = (e: unknown, wrong: string) =>
  e instanceof ApiError && e.status === 401 ? wrong : (e as Error).message

/** Change passphrase: the keys are re-wrapped, nothing is re-encrypted, so no data can be lost. */
export function ChangePassphrase() {
  const { t } = useApp()
  const [old, setOld] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (next.length < 10) return setMsg({ ok: false, text: t('setup.tooShort') })
    if (next !== again) return setMsg({ ok: false, text: t('setup.mismatch') })
    setBusy(true)
    try {
      const r = await api.post<{ recovery_still_works: boolean }>('/api/settings/passphrase', {
        old_passphrase: old,
        new_passphrase: next,
      })
      setMsg({ ok: true, text: t(r.recovery_still_works ? 'settings.passChangedRecovery' : 'settings.passChanged') })
      setOld('')
      setNext('')
      setAgain('')
    } catch (err) {
      setMsg({ ok: false, text: errText(err, t('unlock.wrong')) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-2 max-w-md">
      <label className="block text-sm">
        {t('settings.currentPassphrase')}
        <input
          className="input mt-1"
          type="password"
          autoComplete="current-password"
          value={old}
          onChange={(e) => setOld(e.target.value)}
          required
        />
      </label>
      <label className="block text-sm">
        {t('settings.newPassphrase')}
        <input
          className="input mt-1"
          type="password"
          autoComplete="new-password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          aria-describedby="new-pass-strength"
          required
        />
      </label>
      <PassphraseMeter value={next} id="new-pass-strength" />
      <label className="block text-sm">
        {t('setup.repeat')}
        <input
          className="input mt-1"
          type="password"
          autoComplete="new-password"
          value={again}
          onChange={(e) => setAgain(e.target.value)}
          required
        />
      </label>
      {msg && (
        <p role={msg.ok ? 'status' : 'alert'} className={`text-sm ${msg.ok ? '' : 'text-danger-text'}`}>
          {msg.text}
        </p>
      )}
      <button className="btn btn-primary" disabled={busy || !old || !next}>
        {t('settings.changePassphrase')}
      </button>
    </form>
  )
}

export function RecoverySettings() {
  const { t } = useApp()
  const [enabled, setEnabled] = useState<boolean | null>(null)
  const [pass, setPass] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api.get<{ enabled: boolean }>('/api/settings/recovery').then((r) => setEnabled(r.enabled))
  }, [])

  async function create(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      setCode((await api.post<{ code: string }>('/api/settings/recovery', { passphrase: pass })).code)
      setEnabled(true)
      setPass('')
    } catch (err) {
      setError(errText(err, t('unlock.wrong')))
    }
  }

  async function remove() {
    setError('')
    try {
      await api.post('/api/settings/recovery/remove', { passphrase: pass })
      setEnabled(false)
      setPass('')
    } catch (err) {
      setError(errText(err, t('unlock.wrong')))
    }
  }

  if (code) return <RecoveryKit code={code} onDone={() => setCode('')} />
  return (
    <form onSubmit={create} className="space-y-2 max-w-md">
      <p className="text-sm">{enabled ? t('recovery.enabled') : t('recovery.disabled')}</p>
      <p className="text-sm muted">{t('recovery.offerText')}</p>
      <label className="block text-sm">
        {t('unlock.passphrase')}
        <input
          className="input mt-1"
          type="password"
          autoComplete="current-password"
          value={pass}
          onChange={(e) => setPass(e.target.value)}
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={!pass}>
          {enabled ? t('recovery.replace') : t('recovery.create')}
        </button>
        {enabled && (
          <button type="button" className="btn" disabled={!pass} onClick={remove}>
            {t('recovery.remove')}
          </button>
        )}
      </div>
    </form>
  )
}

export type BackupStatus = {
  last_backup_at: string | null
  days_since: number | null
  due: boolean
  every_days: number
}

function lastBackupText(t: ReturnType<typeof useApp>['t'], b: BackupStatus) {
  if (b.days_since === null) return t('backup.never')
  if (b.days_since === 0) return t('backup.today')
  return t('backup.daysAgo', { n: b.days_since })
}

export function BackupLine({ refreshKey }: { refreshKey?: number }) {
  const { t } = useApp()
  const [b, setB] = useState<BackupStatus | null>(null)
  useEffect(() => {
    api
      .get<BackupStatus>('/api/settings/backup-status')
      .then(setB)
      .catch(() => {})
  }, [refreshKey])
  if (!b) return null
  return (
    <p className={`text-sm ${b.due ? 'text-warn-700 dark:text-warn-300' : 'muted'}`}>
      {t('backup.last')}: {lastBackupText(t, b)}
    </p>
  )
}

/** Weekly prompt on Home to export an encrypted backup. */
export function BackupReminder() {
  const { t } = useApp()
  const [b, setB] = useState<BackupStatus | null>(null)
  useEffect(() => {
    api
      .get<BackupStatus>('/api/settings/backup-status')
      .then(setB)
      .catch(() => {})
  }, [])
  if (!b?.due) return null
  return (
    <div
      role="status"
      className="w-full max-w-xl rounded-xl border border-warn-400/70 bg-warn-50 dark:bg-warn-950 p-3 text-sm flex flex-wrap items-center gap-2"
    >
      <span className="mr-auto">
        💾 {t('backup.reminder')} ({t('backup.last')}: {lastBackupText(t, b)})
      </span>
      <a className="btn btn-primary !py-1" href="#/settings">
        {t('backup.now')}
      </a>
      <button
        className="btn !py-1"
        onClick={async () => {
          await api.post('/api/settings/backup-status/snooze')
          setB({ ...b, due: false })
        }}
      >
        {t('backup.later')}
      </button>
    </div>
  )
}
