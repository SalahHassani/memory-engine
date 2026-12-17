import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { calm, pop } from '../../lib/motion'
import { PopoverCloseCtx, usePopoverClose } from './popoverContext'

type Align = 'start' | 'end'

/** A panel that grows out of its button and shrinks back into it. Escape or a click
 *  outside closes it and focus returns to the button. */
export function Popover({
  button,
  buttonClassName = 'btn',
  buttonLabel,
  children,
  align = 'start',
  label,
  role = 'dialog',
  panelClassName = '',
}: {
  button: ReactNode
  buttonClassName?: string
  /** aria-label for icon-only buttons. */
  buttonLabel?: string
  children: ReactNode
  align?: Align
  label: string
  role?: 'dialog' | 'menu'
  panelClassName?: string
}) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const reduce = useReducedMotion()
  const triggerEl = useRef<HTMLButtonElement>(null)
  const panelEl = useRef<HTMLDivElement>(null)

  const close = useCallback((focusTrigger = true) => {
    setOpen(false)
    if (focusTrigger) triggerEl.current?.focus()
  }, [])
  const closeAndFocus = useCallback(() => close(true), [close])

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node
      if (!panelEl.current?.contains(t) && !triggerEl.current?.contains(t)) close(false)
    }
    document.addEventListener('pointerdown', onDown)
    return () => document.removeEventListener('pointerdown', onDown)
  }, [open, close])

  useEffect(() => {
    if (open)
      panelEl.current?.querySelector<HTMLElement>('[role="menuitem"], button, a, input, select, textarea')?.focus()
  }, [open])

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.stopPropagation()
      close()
    } else if (role === 'menu' && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
      e.preventDefault()
      const items = [...(panelEl.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])') ?? [])]
      const i = items.indexOf(document.activeElement as HTMLElement)
      const next =
        e.key === 'Home'
          ? 0
          : e.key === 'End'
            ? items.length - 1
            : (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
      items[next]?.focus()
    } else if (e.key === 'Tab' && role === 'menu') {
      close(false)
    }
  }

  return (
    <div className="relative inline-block">
      <button
        ref={triggerEl}
        type="button"
        className={buttonClassName}
        aria-label={buttonLabel}
        aria-haspopup={role}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((o) => !o)}
      >
        {button}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            ref={panelEl}
            id={id}
            role={role}
            aria-label={label}
            variants={calm(pop, reduce)}
            initial="hidden"
            animate="show"
            exit="exit"
            onKeyDown={onKeyDown}
            style={{ transformOrigin: align === 'start' ? 'top left' : 'top right' }}
            className={`popover ${align === 'end' ? 'right-0' : 'left-0'} ${panelClassName}`}
          >
            <PopoverCloseCtx.Provider value={closeAndFocus}>{children}</PopoverCloseCtx.Provider>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/** A dropdown menu of actions: arrow keys move, Enter picks, Escape closes. */
export function Menu({
  label,
  button,
  items,
  align = 'start',
}: {
  label: string
  button: ReactNode
  items: { label: string; onSelect: () => void; danger?: boolean; disabled?: boolean }[]
  align?: Align
}) {
  return (
    <Popover label={label} role="menu" align={align} button={button}>
      {items.map((it) => (
        <MenuItem key={it.label} {...it} />
      ))}
    </Popover>
  )
}

function MenuItem({
  label,
  onSelect,
  danger,
  disabled,
}: {
  label: string
  onSelect: () => void
  danger?: boolean
  disabled?: boolean
}) {
  const close = usePopoverClose()
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      className={`menu-item ${danger ? 'menu-item-danger' : ''}`}
      onClick={() => {
        close()
        onSelect()
      }}
    >
      {label}
    </button>
  )
}
