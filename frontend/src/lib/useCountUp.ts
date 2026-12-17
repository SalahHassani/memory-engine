import { useEffect, useState } from 'react'
import { useReducedMotion } from 'framer-motion'

/** Counts from 0 up to `value` once it arrives (ease-out, ~600 ms). Reduced motion: shows it at once. */
export function useCountUp(value: number, ms = 600): number {
  const reduce = useReducedMotion()
  const animate = !reduce && value !== 0
  const [shown, setShown] = useState(0)
  useEffect(() => {
    if (!animate) return
    let frame = 0
    const t0 = performance.now()
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / ms)
      setShown(Math.round(value * (1 - (1 - p) ** 3)))
      if (p < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [value, ms, animate])
  return animate ? shown : value
}
