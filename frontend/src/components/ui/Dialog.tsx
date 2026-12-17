import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useApp } from '../../lib/app'
import { ConfirmCtx, type Ask, type ConfirmOptions } from './hooks'

/** Modal dialog on the native <dialog>: focus stays inside, Escape closes, the page
 *  behind is inert, and focus returns to where it was. */
export function Dialog({
  open,
  onClose,
  title,
  children,
  footer,
  initialFocus,
  sheet = false,
}: {
  open: boolean
  onClose: () => void
  title: string
  children?: ReactNode
  footer?: ReactNode
  /** CSS selector inside the dialog to focus first (e.g. the safe choice). */
  initialFocus?: string
  /** On phones: slide up from the bottom (navigation, long lists). */
  sheet?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      const before = document.activeElement as HTMLElement | null
      d.showModal()
      if (initialFocus) d.querySelector<HTMLElement>(initialFocus)?.focus()
      return () => {
        if (d.open) d.close()
        before?.focus?.() // back to where the user was
      }
    }
  }, [open, initialFocus])

  return (
    <dialog
      ref={ref}
      className={`dialog ${sheet ? 'dialog-sheet' : ''}`}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose() // click on the backdrop
      }}
    >
      {open && (
        <div className="dialog-body">
          <h2 id={titleId} className="dialog-title">
            {title}
          </h2>
          {children}
          {footer && <div className="dialog-footer">{footer}</div>}
        </div>
      )}
    </dialog>
  )
}

/** For destructive actions the safe choice (Cancel) has focus and the red button sits
 *  apart from it. */
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const { t } = useApp()
  const [req, setReq] = useState<(ConfirmOptions & { resolve: (v: boolean) => void }) | null>(null)
  const ask = useCallback<Ask>((o) => new Promise((resolve) => setReq({ ...o, resolve })), [])
  const done = (v: boolean) => {
    req?.resolve(v)
    setReq(null)
  }
  return (
    <ConfirmCtx.Provider value={ask}>
      {children}
      <Dialog
        open={!!req}
        onClose={() => done(false)}
        title={req?.title ?? ''}
        initialFocus={req?.danger ? '[data-cancel]' : '[data-confirm]'}
        footer={
          <>
            <button type="button" className="btn" data-cancel onClick={() => done(false)}>
              {t('ui.cancel')}
            </button>
            <button
              type="button"
              className={`btn ${req?.danger ? 'btn-danger ml-auto' : 'btn-primary'}`}
              data-confirm
              onClick={() => done(true)}
            >
              {req?.confirmLabel}
            </button>
          </>
        }
      >
        {req?.body && <p className="muted">{req.body}</p>}
      </Dialog>
    </ConfirmCtx.Provider>
  )
}
