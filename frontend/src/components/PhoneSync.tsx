import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

export type PhoneStatus = { path: string; exists: boolean; syncthing: boolean; waiting: number; old_files: number }

const STEPS: Key[] = ['phone.step1', 'phone.step2', 'phone.step3', 'phone.step4', 'phone.step5', 'phone.step6']

/** Settings: capture from the phone through Syncthing (Phase 4 spec 2.2). A step-by-step
 * guide, the folder to share, and whether files are arriving. */
export function PhoneSync() {
  const { t } = useApp()
  const [st, setSt] = useState<PhoneStatus | null>(null)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    api
      .get<PhoneStatus>('/api/capture/phone')
      .then(setSt)
      .catch(() => {})
  }, [])

  const copy = async () => {
    if (!st) return
    await navigator.clipboard?.writeText(st.path).catch(() => undefined)
    setCopied(true)
  }

  return (
    <div className="space-y-3">
      <p className="text-sm">{t('phone.intro')}</p>
      {st && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>{t('phone.folder')}</span>
          <code className="chip break-all">{st.path}</code>
          <button className="btn text-sm" onClick={copy}>
            {copied ? t('phone.copied') : t('phone.copy')}
          </button>
          <span className="muted">{st.syncthing ? t('phone.connected') : t('phone.notConnected')}</span>
        </div>
      )}
      {st && st.old_files > 0 && (
        <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
          {t('phone.oldFiles', { n: st.old_files })}
        </p>
      )}
      <ol className="list-decimal pl-5 space-y-1 text-sm">
        {STEPS.map((k) => (
          <li key={k}>{t(k)}</li>
        ))}
      </ol>
      <p className="text-sm muted">{t('phone.privacy')}</p>
    </div>
  )
}
