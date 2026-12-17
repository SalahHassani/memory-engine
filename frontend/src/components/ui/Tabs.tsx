import { motion, useReducedMotion } from 'framer-motion'
import { useId, useRef, type KeyboardEvent } from 'react'
import { move } from '../../lib/motion'

/** Tabs / segmented switch: arrow keys move between tabs, Home/End jump, only the active
 *  tab is in the tab order. The highlight slides between tabs (fades with reduced motion). */
export function Tabs<T extends string>({
  label,
  value,
  onChange,
  tabs,
  panelId,
}: {
  label: string
  value: T
  onChange: (v: T) => void
  tabs: { value: T; label: string }[]
  /** id of the element these tabs control, if any. */
  panelId?: string
}) {
  const reduce = useReducedMotion()
  const group = useId()
  const refs = useRef<(HTMLButtonElement | null)[]>([])

  function onKey(e: KeyboardEvent, i: number) {
    const last = tabs.length - 1
    const next =
      e.key === 'ArrowRight'
        ? i === last
          ? 0
          : i + 1
        : e.key === 'ArrowLeft'
          ? i === 0
            ? last
            : i - 1
          : e.key === 'Home'
            ? 0
            : e.key === 'End'
              ? last
              : -1
    if (next < 0) return
    e.preventDefault()
    onChange(tabs[next].value)
    refs.current[next]?.focus()
  }

  return (
    <div className="tabs-scroll">
      <div role="tablist" aria-label={label} className="tabs">
        {tabs.map((tab, i) => {
          const active = tab.value === value
          return (
            <button
              key={tab.value}
              ref={(el) => {
                refs.current[i] = el
              }}
              type="button"
              role="tab"
              aria-selected={active}
              aria-controls={panelId}
              tabIndex={active ? 0 : -1}
              className={`tab ${active ? 'tab-active' : ''}`}
              onClick={() => onChange(tab.value)}
              onKeyDown={(e) => onKey(e, i)}
            >
              {active && (
                <motion.span
                  layoutId={reduce ? undefined : `tab-${group}`}
                  transition={move}
                  className="tab-highlight"
                  aria-hidden
                />
              )}
              <span className="relative">{tab.label}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
