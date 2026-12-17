import { describe, expect, it } from 'vitest'
import { calm, duration, exitOf, pop, rise } from './motion'

describe('motion presets', () => {
  it('exits are about 20% shorter than entrances', () => {
    expect(exitOf(duration.base)).toBeCloseTo(0.16)
    const popIn = (pop.show as { transition: { duration: number } }).transition.duration
    const popOut = (pop.exit as { transition: { duration: number } }).transition.duration
    expect(popOut).toBeCloseTo(popIn * 0.8)
    expect(popIn * 1000).toBeGreaterThanOrEqual(150)
    expect(popIn * 1000).toBeLessThanOrEqual(250)
  })

  it('popovers start at scale 0.95', () => {
    expect((pop.hidden as { scale: number }).scale).toBe(0.95)
  })

  it('reduced motion keeps only opacity', () => {
    const c = calm(rise, true)
    for (const state of Object.values(c)) {
      expect(Object.keys(state as object).sort()).toEqual(expect.arrayContaining(['transition']))
      expect(state).not.toHaveProperty('y')
      expect(state).not.toHaveProperty('scale')
    }
    expect(calm(rise, false)).toBe(rise)
  })
})
