import { useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'

/** Under a Me Now draft: confidence, copy, "Yes, that's me" / "Not like me" (+ own version). */
export function MeNowDraft({ messageId, draft, sounds }: { messageId: number; draft: string; sounds?: number | null }) {
  const { t } = useApp()
  const [fixing, setFixing] = useState(false)
  const [fixed, setFixed] = useState(draft)
  const [done, setDone] = useState('')
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')

  async function send(verdict: 'me' | 'not_me', text?: string) {
    setError('')
    try {
      const r = await api.post<{ example_id: number | null }>(`/api/messages/${messageId}/feedback`, {
        verdict,
        fixed: text ?? null,
      })
      setDone(r.example_id ? t('meNow.savedFix') : t('meNow.thanks'))
      setFixing(false)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(draft)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard not allowed: the text is on screen to select by hand */
    }
  }

  return (
    <div className="mt-2 flex flex-col items-center gap-2 text-sm" role="group" aria-label={t('mode.me_now')}>
      <div className="flex flex-wrap justify-center gap-2">
        {sounds != null && (
          <span className="chip" title={t('meNow.soundsHint')}>
            {t('meNow.sounds', { n: sounds })}
          </span>
        )}
        <button type="button" className="chip hover:bg-steel-950/5" onClick={copy}>
          📋 {copied ? t('meNow.copied') : t('meNow.copy')}
        </button>
        {!done && (
          <>
            <button type="button" className="chip hover:bg-steel-950/5" onClick={() => send('me')}>
              👍 {t('meNow.yes')}
            </button>
            <button type="button" className="chip hover:bg-steel-950/5" onClick={() => setFixing(true)}>
              ✏️ {t('meNow.no')}
            </button>
          </>
        )}
      </div>
      {fixing && !done && (
        <form
          className="card w-full max-w-xl space-y-2 text-left"
          onSubmit={(e) => {
            e.preventDefault()
            send('not_me', fixed)
          }}
        >
          <label className="block font-medium" htmlFor={`fix-${messageId}`}>
            {t('meNow.fixLabel')}
          </label>
          <textarea
            id={`fix-${messageId}`}
            className="input min-h-28"
            value={fixed}
            onChange={(e) => setFixed(e.target.value)}
            maxLength={20000}
          />
          <div className="flex gap-2">
            <button className="btn btn-primary !py-1">{t('meNow.saveFix')}</button>
            <button type="button" className="btn !py-1" onClick={() => send('not_me')}>
              {t('meNow.no')}
            </button>
          </div>
        </form>
      )}
      {done && <p role="status">{done}</p>}
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </div>
  )
}
