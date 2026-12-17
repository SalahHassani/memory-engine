import { forwardRef, type ButtonHTMLAttributes } from 'react'

export type ButtonVariant = 'default' | 'primary' | 'danger' | 'quiet' | 'link'

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** primary = the one most important action on the screen (orange). */
  variant?: ButtonVariant
  size?: 'sm' | 'md'
  /** Shows a busy state and blocks double clicks; the label stays (no layout jump). */
  busy?: boolean
}

const VARIANT: Record<ButtonVariant, string> = {
  default: 'btn',
  primary: 'btn btn-primary',
  danger: 'btn btn-danger',
  quiet: 'btn btn-quiet',
  link: 'btn-link',
}

/** Buttons say what happens ("Save entry", not "Submit"). Type is "button" unless set. */
export const Button = forwardRef<HTMLButtonElement, Props>(function Button(
  { variant = 'default', size = 'md', busy = false, className = '', disabled, children, type = 'button', ...rest },
  ref,
) {
  const cls = [VARIANT[variant], size === 'sm' && variant !== 'link' ? 'btn-sm' : '', className]
    .filter(Boolean)
    .join(' ')
  return (
    <button ref={ref} type={type} className={cls} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {children}
    </button>
  )
})
