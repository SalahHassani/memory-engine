import { useEffect } from 'react'
import type { ChatMode } from '../lib/api'
import { useApp } from '../lib/app'
import { AVAILABLE_MODES, MODES } from '../lib/modes'

const ICON: Record<ChatMode, string> = { companion: '💬', me_now: '✍️', future_me: '🌅', two_futures: '🔀' }

const typing = (el: EventTarget | null) =>
  el instanceof HTMLElement && (/INPUT|TEXTAREA|SELECT/.test(el.tagName) || el.isContentEditable)

/** Four mode chips (a radio group) plus keyboard shortcuts 1–4 when not typing. */
export function ModeChips({ mode, onChange }: { mode: ChatMode; onChange: (m: ChatMode) => void }) {
  const { t } = useApp()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return
      const m = MODES[Number(e.key) - 1]
      if (m && AVAILABLE_MODES.has(m)) onChange(m)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onChange])

  return (
    <div role="radiogroup" aria-label={t('mode.label')} title={t('mode.shortcut')} className="flex flex-wrap gap-1">
      {MODES.map((m, i) => {
        const ready = AVAILABLE_MODES.has(m)
        return (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={mode === m}
            disabled={!ready}
            title={ready ? `${t(`mode.${m}`)} (${i + 1})` : t('mode.soon')}
            onClick={() => onChange(m)}
            className={`chip ${mode === m ? 'bg-accent-600 text-white border-accent-600' : 'hover:bg-steel-950/5'} disabled:opacity-40`}
          >
            <span aria-hidden="true">{ICON[m]}</span> {t(`mode.${m}`)}
          </button>
        )
      })}
    </div>
  )
}
