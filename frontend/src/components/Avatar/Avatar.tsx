import { motion, useReducedMotion, type TargetAndTransition } from 'framer-motion'
import { useEffect, useState } from 'react'
import { faceFor, levelFor, mouthPath, type AvatarState } from './avatarState'

type Props = {
  state: AvatarState
  mouthOpen?: number
  color?: string
  accent?: string
  shape?: 'blob' | 'round' | 'tall'
  maturity?: number
  name?: string
  size?: number
}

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
}

export function Avatar({
  state,
  mouthOpen = 0,
  color = '#7c9cff',
  accent = '#ffb4a2',
  shape = 'blob',
  maturity = 0,
  name = 'Doppel',
  size = 260,
}: Props) {
  const reduce = useReducedMotion()
  const face = faceFor(state)
  const level = levelFor(maturity)
  const [blink, setBlink] = useState(false)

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
        2500 + Math.random() * 3000,
      )
    }
    loop()
    return () => window.clearTimeout(timer)
  }, [reduce])

  const ring = 2 * Math.PI * 96
  const eyeRy = blink ? 1.2 : 11 * face.eyeScale
  const anim = (a: TargetAndTransition): TargetAndTransition => (reduce ? {} : a)
  const sat = 0.55 + level * 0.09 // more color as the twin matures

  return (
    <figure className="flex flex-col items-center select-none" aria-live="polite">
      <svg viewBox="0 0 200 200" width={size} height={size} role="img" aria-label={`${name} is ${LABELS[state]}`}>
        <defs>
          <radialGradient id="me-body" cx="38%" cy="30%" r="80%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.9" />
            <stop offset="35%" stopColor={color} stopOpacity={sat} />
            <stop offset="100%" stopColor={accent} stopOpacity={Math.min(1, sat + 0.1)} />
          </radialGradient>
          <filter id="me-glow" x="-30%" y="-30%" width="160%" height="160%">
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

        {/* listening glow */}
        {state === 'listening' && (
          <motion.circle
            cx="100"
            cy="104"
            r="80"
            fill={color}
            filter="url(#me-glow)"
            initial={{ opacity: 0.25 }}
            animate={anim({ opacity: [0.2, 0.5, 0.2] })}
            transition={{ duration: 1.4, repeat: Infinity }}
          />
        )}

        <motion.g
          style={{ originX: '100px', originY: '180px' }}
          animate={anim({ scale: state === 'idle' ? [1, 1.025, 1] : 1, rotate: face.headTilt })}
          transition={{
            scale: { duration: 4, repeat: Infinity, ease: 'easeInOut' },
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

          <path d={BODIES[shape]} fill="url(#me-body)" stroke={color} strokeOpacity="0.35" strokeWidth="2" />

          {/* growth details: little sparkles appear as maturity rises */}
          {Array.from({ length: level - 1 }).map((_, i) => (
            <circle key={i} cx={58 + i * 26} cy={48 + (i % 2) * 8} r="2.4" fill="#fff" opacity="0.8" />
          ))}

          {/* brows */}
          <g stroke="#2b2a33" strokeWidth="3" strokeLinecap="round" opacity="0.75">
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
              animate={{ rotate: -face.browTilt }}
              style={{ originX: '126px', originY: '72px' }}
            />
          </g>

          {/* eyes */}
          <motion.ellipse
            cx="74"
            cy="96"
            rx="9"
            fill="#2b2a33"
            animate={{ ry: eyeRy }}
            transition={{ duration: 0.08 }}
          />
          <motion.ellipse
            cx="126"
            cy="96"
            rx="9"
            fill="#2b2a33"
            animate={{ ry: eyeRy }}
            transition={{ duration: 0.08 }}
          />
          <circle cx="77" cy="91" r="2.6" fill="#fff" opacity={blink ? 0 : 0.9} />
          <circle cx="129" cy="91" r="2.6" fill="#fff" opacity={blink ? 0 : 0.9} />

          {face.blush && (
            <g fill="#ff7b8a" opacity="0.35">
              <ellipse cx="56" cy="118" rx="10" ry="6" />
              <ellipse cx="144" cy="118" rx="10" ry="6" />
            </g>
          )}

          {/* mouth */}
          <path
            d={mouthPath(face.mouthCurve, state === 'speaking' ? mouthOpen : 0)}
            fill={state === 'speaking' && mouthOpen > 0.05 ? '#5a2a3a' : 'none'}
            stroke="#2b2a33"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </motion.g>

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
