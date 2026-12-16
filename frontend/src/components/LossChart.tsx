import type { LossPoint } from '../lib/models'

/** Tiny SVG loss chart: training loss (solid) and eval loss (dashed). */
export function LossChart({ points, label }: { points: LossPoint[]; label: string }) {
  const W = 320
  const H = 100
  const xs = points.map((p) => p.step)
  const ys = points.flatMap((p) => [p.loss, p.eval_loss]).filter((v): v is number => v != null)
  if (points.length < 2 || !ys.length) return null
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  const [y0, y1] = [Math.min(...ys), Math.max(...ys)]
  const sx = (x: number) => ((x - x0) / (x1 - x0 || 1)) * (W - 8) + 4
  const sy = (y: number) => H - 4 - ((y - y0) / (y1 - y0 || 1)) * (H - 8)
  const path = (key: 'loss' | 'eval_loss') =>
    points
      .filter((p) => p[key] != null)
      .map((p, i) => `${i ? 'L' : 'M'}${sx(p.step).toFixed(1)},${sy(p[key] as number).toFixed(1)}`)
      .join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-md h-28" role="img" aria-label={label}>
      <path d={path('loss')} fill="none" stroke="currentColor" strokeWidth="1.5" className="text-indigo-600" />
      <path
        d={path('eval_loss')}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeDasharray="4 3"
        className="text-amber-600"
      />
    </svg>
  )
}
