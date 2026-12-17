import type { Transition, Variants } from 'framer-motion'

/**
 * Shared motion presets (Phase 6 step 1). Use these instead of ad-hoc durations.
 * Entrances ease out, on-screen moves ease in-out, exits are ~20% shorter than entrances,
 * no spring bounce for ordinary UI. Values match the CSS tokens in styles/tokens.css.
 * Decorative avatar animation keeps its own timing.
 */
export const ease = {
  out: [0.22, 1, 0.36, 1],
  inOut: [0.65, 0, 0.35, 1],
  in: [0.55, 0, 1, 0.45],
} as const

export const duration = { fast: 0.15, base: 0.2, slow: 0.3 } as const

/** Exit time for a given entrance time. */
export const exitOf = (enter: number) => Math.round(enter * 0.8 * 1000) / 1000

export const enter: Transition = { duration: duration.base, ease: ease.out }
export const exit: Transition = { duration: exitOf(duration.base), ease: ease.in }
export const move: Transition = { duration: duration.slow, ease: ease.inOut }

/** Fade + small rise: cards, panels, page sections. */
export const rise: Variants = {
  hidden: { opacity: 0, y: 6 },
  show: { opacity: 1, y: 0, transition: enter },
  exit: { opacity: 0, y: 4, transition: exit },
}

/** Popovers and dropdowns: grow from the trigger (set transformOrigin), start at 0.95. */
export const pop: Variants = {
  hidden: { opacity: 0, scale: 0.95 },
  show: { opacity: 1, scale: 1, transition: { duration: duration.fast + 0.03, ease: ease.out } },
  exit: { opacity: 0, scale: 0.95, transition: { duration: exitOf(duration.fast + 0.03), ease: ease.in } },
}

/** Lists: rows come in ~30 ms apart. Put on the parent; children use `rise`. */
export const stagger: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.03 } },
}

/** Icon swaps: crossfade with a little scale and blur. */
export const iconSwap: Variants = {
  hidden: { opacity: 0, scale: 0.8, filter: 'blur(2px)' },
  show: { opacity: 1, scale: 1, filter: 'blur(0px)', transition: { duration: duration.fast, ease: ease.out } },
  exit: { opacity: 0, scale: 0.8, filter: 'blur(2px)', transition: { duration: exitOf(duration.fast), ease: ease.in } },
}

/** Pressed buttons and tappable cards. */
export const press = { scale: 0.97 } as const

/** Soft pulse after a successful action. */
export const successPulse = { scale: [1, 1.04, 1], transition: { duration: 0.35, ease: ease.out } }

/** Wrong passphrase / invalid input: short horizontal shake. */
export const errorShake = { x: [0, -6, 6, -4, 4, 0], transition: { duration: 0.32, ease: ease.inOut } }

/** With reduced motion: keep only opacity (no movement, no scale, no blur). */
export function calm(v: Variants, reduce: boolean | null): Variants {
  if (!reduce) return v
  const out: Variants = {}
  for (const [k, val] of Object.entries(v)) {
    if (typeof val !== 'object' || val === null) continue
    const { opacity } = val as { opacity?: number }
    out[k] = {
      ...(opacity !== undefined ? { opacity } : {}),
      transition: { duration: duration.fast, staggerChildren: 0 },
    }
  }
  return out
}
