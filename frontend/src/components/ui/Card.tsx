import type { HTMLAttributes, ReactNode } from 'react'

/** A surface that groups related things (common region). Title is optional. */
export function Card({
  title,
  actions,
  className = '',
  children,
  ...rest
}: Omit<HTMLAttributes<HTMLElement>, 'title'> & { title?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={`card ${className}`} {...rest}>
      {(title || actions) && (
        <header className="card-header">
          {title && <h2 className="card-title">{title}</h2>}
          {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  )
}

/** Loading placeholder shaped like the content that is coming (instead of a spinner). */
export function Skeleton({ lines = 3, className = '', label }: { lines?: number; className?: string; label: string }) {
  return (
    <div className={`space-y-2 ${className}`} role="status" aria-busy="true" aria-label={label}>
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton h-4" style={{ width: `${i === lines - 1 ? 60 : 100 - i * 6}%` }} />
      ))}
    </div>
  )
}
