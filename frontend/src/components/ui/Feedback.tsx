/* Empty states, error notes and the undo bar (Phase 4 spec 6). */
import type { ReactNode } from 'react'
import { useApp } from '../../lib/app'

/** First use: one line on what this is, and the first action. */
export function EmptyState({
  icon,
  title,
  hint,
  action,
}: {
  icon: string
  title: string
  hint?: string
  action?: ReactNode
}) {
  return (
    <div className="card text-center space-y-2 py-8" role="status">
      <div className="text-3xl" aria-hidden>
        {icon}
      </div>
      <p className="font-medium">{title}</p>
      {hint && <p className="text-sm muted">{hint}</p>}
      {action && <div className="pt-1">{action}</div>}
    </div>
  )
}

/** Errors say what happened and what to do, in plain words. */
export function ErrorNote({ error, onRetry }: { error: string; onRetry?: () => void }) {
  const { t } = useApp()
  if (!error) return null
  return (
    <p role="alert" className="text-sm text-danger-700 dark:text-danger-300 flex flex-wrap items-center gap-2">
      <span>{error}</span>
      {onRetry && (
        <button type="button" className="underline" onClick={onRetry}>
          {t('ui.retry')}
        </button>
      )}
    </p>
  )
}

export function UndoBar({ items, undo }: { items: { id: number; label: string }[]; undo: (id: number) => void }) {
  const { t } = useApp()
  if (!items.length) return null
  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 space-y-2 w-[min(92vw,28rem)]" aria-live="polite">
      {items.map((x) => (
        <div key={x.id} className="card !py-2 flex items-center gap-3 shadow-lg text-sm">
          <span className="flex-1">{x.label}</span>
          <button type="button" className="underline font-medium" onClick={() => undo(x.id)}>
            {t('ui.undo')}
          </button>
        </div>
      ))}
    </div>
  )
}
