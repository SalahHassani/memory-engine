import { useCallback, useEffect, useRef, useState } from 'react'

type Pending = { id: number; label: string; run: () => Promise<unknown>; restore?: () => void }

/** Undo for destructive actions: the action waits a few seconds and can be taken back.
 *  Pending actions still run if the page is left. */
export function useUndo(ms = 6000) {
  const [items, setItems] = useState<Pending[]>([])
  const timers = useRef(new Map<number, number>())
  const live = useRef(new Map<number, Pending>())

  const fire = useCallback((id: number) => {
    const p = live.current.get(id)
    live.current.delete(id)
    timers.current.delete(id)
    setItems((xs) => xs.filter((x) => x.id !== id))
    if (p) p.run().catch(() => p.restore?.())
  }, [])

  const schedule = useCallback(
    (label: string, run: () => Promise<unknown>, restore?: () => void) => {
      const id = Date.now() + Math.random()
      const p = { id, label, run, restore }
      live.current.set(id, p)
      setItems((xs) => [...xs, p])
      timers.current.set(
        id,
        window.setTimeout(() => fire(id), ms),
      )
    },
    [fire, ms],
  )

  const undo = useCallback((id: number) => {
    window.clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    const p = live.current.get(id)
    live.current.delete(id)
    setItems((xs) => xs.filter((x) => x.id !== id))
    p?.restore?.()
  }, [])

  useEffect(() => {
    const t = timers.current
    const l = live.current
    return () => {
      // Leaving the page: do what was asked now instead of dropping it.
      t.forEach((h) => window.clearTimeout(h))
      l.forEach((p) => p.run().catch(() => {}))
    }
  }, [])

  return { items, schedule, undo }
}
