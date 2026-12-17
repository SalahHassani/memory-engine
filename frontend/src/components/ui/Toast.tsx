import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { useCallback, useRef, useState, type ReactNode } from 'react'
import { calm, rise } from '../../lib/motion'
import { useApp } from '../../lib/app'
import { ToastCtx, type Show, type Tone, type ToastAction } from './hooks'

type Toast = { id: number; text: string; tone: Tone; action?: ToastAction }

/** Errors stay until closed; others fade after a few seconds (paused while the pointer
 *  is over them). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useApp()
  const reduce = useReducedMotion()
  const [toasts, setToasts] = useState<Toast[]>([])
  const timers = useRef(new Map<number, number>())
  const remaining = useRef(new Map<number, number>())

  const dismiss = useCallback((id: number) => {
    window.clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    remaining.current.delete(id)
    setToasts((xs) => xs.filter((x) => x.id !== id))
  }, [])

  const arm = useCallback(
    (id: number, ms: number) => {
      remaining.current.set(id, ms)
      timers.current.set(
        id,
        window.setTimeout(() => dismiss(id), ms),
      )
    },
    [dismiss],
  )

  const show = useCallback<Show>(
    (text, o = {}) => {
      const id = Date.now() + Math.random()
      const tone = o.tone ?? 'info'
      setToasts((xs) => [...xs.slice(-2), { id, text, tone, action: o.action }])
      if (tone !== 'error') arm(id, o.ms ?? 5000)
    },
    [arm],
  )

  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div className="toast-region" role="region" aria-label={t('ui.notifications')}>
        <div aria-live="polite" className="space-y-2">
          <AnimatePresence initial={false}>
            {toasts.map((x) => (
              <motion.div
                key={x.id}
                layout={!reduce}
                variants={calm(rise, reduce)}
                initial="hidden"
                animate="show"
                exit="exit"
                className={`toast toast-${x.tone}`}
                role={x.tone === 'error' ? 'alert' : 'status'}
                onPointerEnter={() => window.clearTimeout(timers.current.get(x.id))}
                onPointerLeave={() => x.tone !== 'error' && arm(x.id, 2500)}
              >
                <span className="flex-1">{x.text}</span>
                {x.action && (
                  <button
                    type="button"
                    className="btn-link font-medium"
                    onClick={() => {
                      x.action?.run()
                      dismiss(x.id)
                    }}
                  >
                    {x.action.label}
                  </button>
                )}
                <button type="button" className="toast-close" aria-label={t('ui.close')} onClick={() => dismiss(x.id)}>
                  ×
                </button>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>
    </ToastCtx.Provider>
  )
}
