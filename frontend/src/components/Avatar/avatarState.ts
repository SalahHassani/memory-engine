import type { Mood } from '../../lib/api'

export type Activity = 'idle' | 'listening' | 'thinking' | 'speaking'
export type AvatarState = Activity | 'happy' | 'curious' | 'concerned' | 'proud' | 'thoughtful' | 'surprised' | 'sleepy'

/** Activity wins over mood; when idle, the last reply's mood shows for a while.
 * Idle life: typing makes the twin curious; late at night (23:00-05:00) it gets sleepy. */
export function resolveState(
  activity: Activity,
  mood: Mood | null,
  opts: { typing?: boolean; hour?: number } = {},
): AvatarState {
  if (activity !== 'idle') return activity
  if (mood && mood !== 'neutral') return mood
  if (opts.typing) return 'curious'
  if (opts.hour !== undefined && (opts.hour >= 23 || opts.hour < 5)) return 'sleepy'
  return 'idle'
}

/** Twin Score milestones that get a small celebration. */
export const MILESTONES = [25, 50, 75, 100]
/** The highest milestone crossed when going from `prev` to `now`, or null. */
export function milestoneReached(prev: number, now: number): number | null {
  const hit = MILESTONES.filter((m) => prev < m && now >= m)
  return hit.length ? hit[hit.length - 1] : null
}

export type Face = {
  mouthCurve: number // -1 frown .. 1 smile
  browTilt: number // degrees; positive = worried
  browLift: number // px; one-sided lift for curious
  eyeScale: number
  headTilt: number
  blush: boolean
  gazeY?: number // px; eyes look up (negative) or down
  mouthO?: boolean // small round "o" (surprised)
}

export function faceFor(state: AvatarState): Face {
  switch (state) {
    case 'happy':
      return { mouthCurve: 1, browTilt: 0, browLift: 0, eyeScale: 0.85, headTilt: 0, blush: true }
    case 'curious':
      return { mouthCurve: 0.3, browTilt: 0, browLift: 5, eyeScale: 1.1, headTilt: -7, blush: false }
    case 'concerned':
      return { mouthCurve: -0.5, browTilt: 12, browLift: 0, eyeScale: 1, headTilt: 3, blush: false }
    case 'proud':
      return { mouthCurve: 0.9, browTilt: -3, browLift: 2, eyeScale: 0.75, headTilt: -2, blush: true }
    case 'thoughtful':
      return { mouthCurve: 0.1, browTilt: -6, browLift: 4, eyeScale: 0.95, headTilt: -5, blush: false, gazeY: -4 }
    case 'surprised':
      return { mouthCurve: 0, browTilt: 0, browLift: 7, eyeScale: 1.35, headTilt: 0, blush: false, mouthO: true }
    case 'sleepy':
      return { mouthCurve: 0.15, browTilt: 4, browLift: 0, eyeScale: 0.3, headTilt: 6, blush: false, gazeY: 2 }
    case 'listening':
      return { mouthCurve: 0.25, browTilt: 0, browLift: 2, eyeScale: 1.1, headTilt: 4, blush: false }
    case 'thinking':
      return { mouthCurve: 0, browTilt: -4, browLift: 3, eyeScale: 0.95, headTilt: -3, blush: false }
    case 'speaking':
      return { mouthCurve: 0.4, browTilt: 0, browLift: 0, eyeScale: 1, headTilt: 0, blush: false }
    default:
      return { mouthCurve: 0.45, browTilt: 0, browLift: 0, eyeScale: 1, headTilt: 0, blush: false }
  }
}

/** Visual growth: 0..100 maturity → level 1..5 (more detail and color). */
export function levelFor(score: number): number {
  return Math.min(5, 1 + Math.floor(Math.max(0, score) / 20))
}

export function mouthPath(curve: number, open: number, viseme: 'closed' | 'open' | 'wide' | 'round' = 'open'): string {
  // Mouth centred at (100,128). curve bends the line, open adds a lower lip.
  const c = 128 + curve * 9
  if (open > 0.05 && viseme === 'round') {
    const r = 5 + open * 6 // small "o"
    return `M${100 - r} 130 Q100 ${130 - r * 1.3} ${100 + r} 130 Q100 ${130 + r * 1.3} ${100 - r} 130 Z`
  }
  if (open > 0.05 && viseme === 'wide') {
    const o = 128 + 2 + open * 7 // wide and flat, like "ee"
    return `M80 128 Q100 ${c - 1} 120 128 Q100 ${o + curve * 3} 80 128 Z`
  }
  if (open > 0.05 && viseme !== 'closed') {
    const o = 128 + 4 + open * 14
    return `M84 128 Q100 ${c} 116 128 Q100 ${o + curve * 4} 84 128 Z`
  }
  return `M84 128 Q100 ${c} 116 128`
}

/** Blend two #rrggbb colors; t = 0 gives a, t = 1 gives b. */
export function mixHex(a: string, b: string, t: number): string {
  const p = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
  const [x, y] = [p(a), p(b)]
  return (
    '#' +
    x
      .map((v, i) =>
        Math.round(v + (y[i] - v) * t)
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  )
}
