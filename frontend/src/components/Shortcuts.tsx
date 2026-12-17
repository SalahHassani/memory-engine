import { useEffect, useRef, useState } from 'react'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

/** Keyboard shortcuts everywhere (spec section 8, item 8): "g" then a letter jumps to a page,
 * "/" focuses the main text box, "?" shows this list. Ignored while typing in a field. */
const GO: Record<string, string> = {
  h: 'home',
  j: 'journal',
  m: 'memory',
  o: 'goals',
  d: 'dataset',
  i: 'interview',
  p: 'import',
  t: 'twin',
  w: 'growth',
  e: 'health',
  n: 'people',
  c: 'opinions',
  r: 'practice',
  y: 'lifestory',
  v: 'vault',
  s: 'settings',
}

const typing = (el: EventTarget | null) =>
  el instanceof HTMLElement && (/INPUT|TEXTAREA|SELECT/.test(el.tagName) || el.isContentEditable)

export function Shortcuts() {
  const { t } = useApp()
  const [open, setOpen] = useState(false)
  const pending = useRef(0)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return
      if (e.key === 'Escape') return setOpen(false)
      if (e.key === '?') {
        e.preventDefault()
        return setOpen((o) => !o)
      }
      if (e.key === '/') {
        const box = document.querySelector<HTMLElement>('main input:not([type=hidden]), main textarea')
        if (box) {
          e.preventDefault()
          box.focus()
        }
        return
      }
      if (pending.current && Date.now() - pending.current < 1500 && GO[e.key]) {
        e.preventDefault()
        pending.current = 0
        window.location.hash = `#/${GO[e.key]}`
        document.getElementById('main')?.focus()
        return
      }
      pending.current = e.key === 'g' ? Date.now() : 0
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    if (open) closeRef.current?.focus()
  }, [open])

  if (!open) return null
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-steel-950/40 p-4"
      onClick={() => setOpen(false)}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="shortcuts-title"
        className="card w-full max-w-md space-y-3"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="shortcuts-title" className="font-semibold">
          {t('shortcuts.title')}
        </h2>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          {Object.entries(GO).map(([k, page]) => (
            <div key={k} className="contents">
              <dt>
                <kbd className="chip font-mono">g</kbd> <kbd className="chip font-mono">{k}</kbd>
              </dt>
              <dd>{t(`nav.${page}` as Key)}</dd>
            </div>
          ))}
          <dt>
            <kbd className="chip font-mono">Ctrl</kbd> <kbd className="chip font-mono">K</kbd>
          </dt>
          <dd>{t('search.open')}</dd>
          <dt>
            <kbd className="chip font-mono">/</kbd>
          </dt>
          <dd>{t('shortcuts.focus')}</dd>
          <dt>
            <kbd className="chip font-mono">Space</kbd>
          </dt>
          <dd>{t('shortcuts.talk')}</dd>
          <dt>
            <kbd className="chip font-mono">1</kbd>–<kbd className="chip font-mono">4</kbd>
          </dt>
          <dd>{t('shortcuts.modes')}</dd>
          <dt>
            <kbd className="chip font-mono">?</kbd>
          </dt>
          <dd>{t('shortcuts.help')}</dd>
        </dl>
        <p className="text-xs muted">{t('shortcuts.pages')}</p>
        <button ref={closeRef} className="btn" onClick={() => setOpen(false)}>
          {t('common.close')}
        </button>
      </div>
    </div>
  )
}
