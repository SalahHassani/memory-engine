import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Avatar } from './Avatar'
import { faceFor, levelFor, mouthPath, resolveState } from './avatarState'

describe('avatar state', () => {
  it('activity wins over mood', () => {
    expect(resolveState('thinking', 'happy')).toBe('thinking')
    expect(resolveState('idle', 'concerned')).toBe('concerned')
    expect(resolveState('idle', 'neutral')).toBe('idle')
    expect(resolveState('idle', null)).toBe('idle')
  })
  it('faces differ by emotion', () => {
    expect(faceFor('happy').mouthCurve).toBeGreaterThan(0)
    expect(faceFor('concerned').mouthCurve).toBeLessThan(0)
    expect(faceFor('happy').blush).toBe(true)
  })
  it('grows with maturity', () => {
    expect(levelFor(0)).toBe(1)
    expect(levelFor(55)).toBe(3)
    expect(levelFor(100)).toBe(5)
  })
  it('opens the mouth only when speaking', () => {
    expect(mouthPath(0, 0)).not.toContain('Z')
    expect(mouthPath(0, 0.8)).toContain('Z')
  })
})

describe('<Avatar>', () => {
  it('has a screen-reader label with name and state', () => {
    render(<Avatar state="listening" name="Doppel" />)
    expect(screen.getByRole('img', { name: 'Doppel is listening' })).toBeInTheDocument()
  })
})
