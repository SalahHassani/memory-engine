import { motion, useReducedMotion, type TargetAndTransition } from 'framer-motion'
import { useEffect, useId, useRef, useState } from 'react'
import { faceFor, levelFor, mixHex, mouthPath, type AvatarState } from './avatarState'

type Props = {
  state: AvatarState
  mouthOpen?: number
  /** Mouth shape from the real audio (Phase 3 lip sync). */
  viseme?: 'closed' | 'open' | 'wide' | 'round'
  color?: string
  accent?: string
  shape?: 'blob' | 'round' | 'tall'
  maturity?: number
  name?: string
  size?: number
  /** Future Me: years ahead (0 = today). Same character, older and calmer: silver accent,
   * slower motion, a soft different glow; the change grows a little with the years. */
  future?: number
  /** Eyes follow the mouse pointer (idle life). Off with reduced motion. */
  followCursor?: boolean
  /** A Twin Score milestone just reached (25/50/75/100): a short celebration. */
  milestone?: number | null
  /** Translated screen-reader label (falls back to English). */
  label?: string
}

const SILVER = '#c3c7d1'

const BODIES = {
  blob: 'M100 22 C150 22 178 58 178 104 C178 152 146 182 100 182 C54 182 22 152 22 104 C22 58 50 22 100 22 Z',
  round: 'M100 24 A78 78 0 1 1 99.9 24 Z',
  tall: 'M100 14 C142 14 166 48 166 98 C166 156 140 186 100 186 C60 186 34 156 34 98 C34 48 58 14 100 14 Z',
}

const LABELS: Record<AvatarState, string> = {
  idle: 'resting',
  listening: 'listening',
  thinking: 'thinking',
  speaking: 'speaking',
  happy: 'happy',
  curious: 'curious',
  concerned: 'concerned',
  proud: 'proud',
  thoughtful: 'thoughtful',
  surprised: 'surprised',
  sleepy: 'sleepy',
}

export function Avatar({
  state,
  mouthOpen = 0,
  viseme = 'open',
  color = '#7c9cff',
  accent = '#ffb4a2',
  shape = 'blob',
  maturity = 0,
  name = 'Doppel',
  size = 260,
  future = 0,
  followCursor = true,
  milestone = null,
  label,
}: Props) {
  const uid = 'me' + useId().replace(/[^a-zA-Z0-9_-]/g, '') // unique ids: several avatars can share a page
  const reduce = useReducedMotion()
  const f = Math.max(0, Math.min(1, future / 30)) // 0..1
  const isFuture = future > 0
  if (isFuture) {
    accent = mixHex(accent, SILVER, 0.45 + 0.4 * f)
    color = mixHex(color, '#8fa3c7', 0.15 + 0.25 * f)
  }
  const browColor = isFuture ? mixHex('#2b2a33', '#aeb3be', 0.3 + 0.6 * f) : '#2b2a33'
  const calm = isFuture ? 1 + 0.8 * f : 1 // slower breathing and blinking
  const face = faceFor(state)
  const level = levelFor(maturity)
  const [blink, setBlink] = useState(false)
  const svgRef = useRef<SVGSVGElement>(null)
  const [gaze, setGaze] = useState({ x: 0, y: 0 })

  // Idle life: the eyes follow the pointer a little (max 3 px).
  useEffect(() => {
    if (reduce || !followCursor) return
    let frame = 0
    const onMove = (e: PointerEvent) => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const r = svgRef.current?.getBoundingClientRect()
        if (!r || !r.width) return
        const dx = (e.clientX - (r.left + r.width / 2)) / r.width
        const dy = (e.clientY - (r.top + r.height / 2)) / r.height
        const clamp = (v: number) => Math.max(-3, Math.min(3, v * 6))
        setGaze({ x: clamp(dx), y: clamp(dy) })
      })
    }
    window.addEventListener('pointermove', onMove)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('pointermove', onMove)
    }
  }, [reduce, followCursor])

  useEffect(() => {
    if (reduce) return
    let timer: number
    const loop = () => {
      timer = window.setTimeout(
        () => {
          setBlink(true)
          window.setTimeout(() => setBlink(false), 140)
          loop()
        },
        (2500 + Math.random() * 3000) * calm,
      )
    }
    loop()
    return () => window.clearTimeout(timer)
  }, [reduce, calm])

  const ring = 2 * Math.PI * 96
  const eyeRy = blink ? 1.2 : 11 * face.eyeScale
  const anim = (a: TargetAndTransition): TargetAndTransition => (reduce ? {} : a)
  const sat = 0.55 + level * 0.09 // more color as the twin matures

  return (
    <figure className="flex flex-col items-center select-none" aria-live="polite">
      <svg
        viewBox="0 0 200 200"
        width={size}
        height={size}
        ref={svgRef}
        role="img"
        aria-label={
          label ?? `${name} is ${LABELS[state]}${isFuture ? `, as your future self ${future} years ahead` : ''}`
        }
        data-future={isFuture ? future : undefined}
        data-viseme={viseme}
        data-state={state}
      >
        <defs>
          <radialGradient id={`${uid}-body`} cx="38%" cy="30%" r="80%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.9" />
            <stop offset="35%" stopColor={color} stopOpacity={sat} />
            <stop offset="100%" stopColor={accent} stopOpacity={Math.min(1, sat + 0.1)} />
          </radialGradient>
          <filter id={`${uid}-glow`} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="6" />
          </filter>
        </defs>

        {/* maturity ring */}
        <circle cx="100" cy="100" r="96" fill="none" stroke="currentColor" strokeOpacity="0.08" strokeWidth="4" />
        <motion.circle
          cx="100"
          cy="100"
          r="96"
          fill="none"
          stroke={color}
          strokeWidth="4"
          strokeLinecap="round"
          transform="rotate(-90 100 100)"
          strokeDasharray={ring}
          initial={false}
          animate={{ strokeDashoffset: ring * (1 - Math.min(100, maturity) / 100) }}
          transition={{ duration: reduce ? 0 : 1.2 }}
        />

        {/* Future Me: a soft, slow, silver-blue glow behind the body */}
        {isFuture && (
          <motion.circle
            cx="100"
            cy="104"
            r="86"
            fill="#bfe3ff"
            filter={`url(#${uid}-glow)`}
            initial={{ opacity: 0.25 + 0.15 * f }}
            animate={anim({ opacity: [0.2 + 0.1 * f, 0.38 + 0.15 * f, 0.2 + 0.1 * f] })}
            transition={{ duration: 6 * calm, repeat: Infinity, ease: 'easeInOut' }}
            data-testid="future-glow"
          />
        )}

        {/* listening glow */}
        {state === 'listening' && (
          <motion.circle
            cx="100"
            cy="104"
            r="80"
            fill={color}
            filter={`url(#${uid}-glow)`}
            initial={{ opacity: 0.25 }}
            animate={anim({ opacity: [0.2, 0.5, 0.2] })}
            transition={{ duration: 1.4, repeat: Infinity }}
          />
        )}

        <motion.g
          style={{ originX: '100px', originY: '180px' }}
          animate={anim({ scale: state === 'idle' ? [1, 1.025, 1] : 1, rotate: face.headTilt })}
          transition={{
            scale: { duration: 4 * calm, repeat: Infinity, ease: 'easeInOut' },
            rotate: { type: 'spring', stiffness: 80 },
          }}
        >
          {/* ears perk up when listening */}
          <motion.ellipse
            cx="34"
            cy="92"
            rx="10"
            ry="16"
            fill={accent}
            opacity={0.9}
            animate={anim({ ry: state === 'listening' ? 22 : 14, cy: state === 'listening' ? 84 : 92 })}
          />
          <motion.ellipse
            cx="166"
            cy="92"
            rx="10"
            ry="16"
            fill={accent}
            opacity={0.9}
            animate={anim({ ry: state === 'listening' ? 22 : 14, cy: state === 'listening' ? 84 : 92 })}
          />

          <path d={BODIES[shape]} fill={`url(#${uid}-body)`} stroke={color} strokeOpacity="0.35" strokeWidth="2" />

          {/* growth details: little sparkles appear as maturity rises */}
          {Array.from({ length: level - 1 }).map((_, i) => (
            <circle key={i} cx={58 + i * 26} cy={48 + (i % 2) * 8} r="2.4" fill="#fff" opacity="0.8" />
          ))}

          {/* brows */}
          <g stroke={browColor} strokeWidth="3" strokeLinecap="round" opacity="0.75">
            <motion.line
              x1="64"
              x2="84"
              y1="72"
              y2="72"
              animate={{ rotate: face.browTilt, y: -face.browLift }}
              style={{ originX: '74px', originY: '72px' }}
            />
            <motion.line
              x1="116"
              x2="136"
              y1="72"
              y2="72"
              animate={{ rotate: -face.browTilt, y: face.mouthO ? -face.browLift : 0 }}
              style={{ originX: '126px', originY: '72px' }}
            />
          </g>

          {/* eyes */}
          <motion.ellipse
            cx={74 + gaze.x}
            cy={96 + (face.gazeY ?? 0) + gaze.y}
            rx="9"
            fill="#2b2a33"
            animate={{ ry: eyeRy }}
            transition={{ duration: 0.08 }}
          />
          <motion.ellipse
            cx={126 + gaze.x}
            cy={96 + (face.gazeY ?? 0) + gaze.y}
            rx="9"
            fill="#2b2a33"
            animate={{ ry: eyeRy }}
            transition={{ duration: 0.08 }}
          />
          <circle
            cx={77 + gaze.x}
            cy={91 + (face.gazeY ?? 0) + gaze.y}
            r="2.6"
            fill="#fff"
            opacity={blink || state === 'sleepy' ? 0 : 0.9}
          />
          <circle
            cx={129 + gaze.x}
            cy={91 + (face.gazeY ?? 0) + gaze.y}
            r="2.6"
            fill="#fff"
            opacity={blink || state === 'sleepy' ? 0 : 0.9}
          />

          {/* Future Me: faint smile lines that deepen a little with the years */}
          {isFuture && f > 0.2 && (
            <g stroke="#2b2a33" strokeWidth="1.2" strokeLinecap="round" fill="none" opacity={0.15 + 0.25 * f}>
              <path d="M58 92 q-5 -2 -7 -6 M58 99 q-6 1 -8 4" />
              <path d="M142 92 q5 -2 7 -6 M142 99 q6 1 8 4" />
            </g>
          )}

          {face.blush && (
            <g fill="#ff7b8a" opacity="0.35">
              <ellipse cx="56" cy="118" rx="10" ry="6" />
              <ellipse cx="144" cy="118" rx="10" ry="6" />
            </g>
          )}

          {/* mouth */}
          <path
            d={
              state === 'speaking'
                ? mouthPath(face.mouthCurve, mouthOpen, viseme)
                : mouthPath(face.mouthCurve, face.mouthO ? 0.45 : 0, 'round')
            }
            fill={(state === 'speaking' && mouthOpen > 0.05 && viseme !== 'closed') || face.mouthO ? '#5a2a3a' : 'none'}
            stroke="#2b2a33"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </motion.g>

        {/* sleepy: a slow little "z" */}
        {state === 'sleepy' && (
          <motion.text
            x="150"
            y="40"
            fontSize="18"
            fill={color}
            animate={anim({ y: [40, 28, 40], opacity: [0.2, 0.8, 0.2] })}
            transition={{ duration: 3, repeat: Infinity }}
          >
            z
          </motion.text>
        )}

        {/* milestone: the ring pulses outward once */}
        {milestone !== null && (
          <motion.circle
            cx="100"
            cy="100"
            r="96"
            fill="none"
            stroke={accent}
            strokeWidth="4"
            initial={{ opacity: 0.9, scale: 1 }}
            animate={anim({ opacity: [0.9, 0], scale: [1, 1.08] })}
            transition={{ duration: 1.6, repeat: 2 }}
            style={{ originX: '100px', originY: '100px' }}
            data-testid="milestone"
          />
        )}

        {/* thinking dots */}
        {state === 'thinking' && (
          <g fill={color}>
            {[0, 1, 2].map((i) => (
              <motion.circle
                key={i}
                cx={84 + i * 16}
                cy="12"
                r="5"
                animate={anim({ y: [0, -6, 0], opacity: [0.4, 1, 0.4] })}
                transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15 }}
              />
            ))}
          </g>
        )}
      </svg>
      <figcaption className="sr-only">{name}</figcaption>
    </figure>
  )
}
