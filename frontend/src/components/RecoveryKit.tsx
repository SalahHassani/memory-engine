import { useState } from 'react'
import { useApp } from '../lib/app'

/** Shows a freshly created recovery code once, with print and a "saved it" check. */
export function RecoveryKit({ code, onDone }: { code: string; onDone: () => void }) {
  const { t, settings } = useApp()
  const [saved, setSaved] = useState(false)
  return (
    <div className="space-y-3">
      <div id="recovery-kit" className="rounded-xl border-2 border-dashed border-[var(--color-line)] p-4 space-y-2">
        <p className="font-semibold">{t('recovery.kitTitle')}</p>
        {settings?.user_name && <p className="text-sm">{settings.user_name}</p>}
        <p className="font-mono text-xl tracking-wider break-all select-all" aria-label={t('recovery.code')}>
          {code}
        </p>
        <p className="text-xs muted">{t('recovery.kitHelp')}</p>
        <p className="text-xs muted">{new Date().toLocaleDateString()}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn" onClick={() => window.print()}>
          🖨️ {t('recovery.print')}
        </button>
      </div>
      <label className="flex gap-2 items-start text-sm">
        <input type="checkbox" className="mt-1" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
        {t('recovery.saved')}
      </label>
      <button type="button" className="btn btn-primary" disabled={!saved} onClick={onDone}>
        {t('recovery.done')}
      </button>
    </div>
  )
}
