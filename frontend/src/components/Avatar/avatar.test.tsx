import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Avatar } from './Avatar'
import { faceFor, levelFor, mixHex, mouthPath, resolveState } from './avatarState'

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

describe('Future Me look', () => {
  it('blends colors toward silver', () => {
    expect(mixHex('#000000', '#ffffff', 0)).toBe('#000000')
    expect(mixHex('#000000', '#ffffff', 1)).toBe('#ffffff')
    expect(mixHex('#000000', '#ffffff', 0.5)).toBe('#808080')
  })
  it('shows the future glow and says so only in Future Me', () => {
    const { rerender } = render(<Avatar state="idle" name="Doppel" />)
    expect(screen.queryByTestId('future-glow')).toBeNull()
    rerender(<Avatar state="idle" name="Doppel" future={10} />)
    expect(screen.getByTestId('future-glow')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /future self 10 years ahead/ })).toBeInTheDocument()
  })
})

describe('Phase 3 avatar upgrades', () => {
  it('has the new expressions and idle life', async () => {
    const { faceFor, resolveState, milestoneReached } = await import('./avatarState')
    expect(faceFor('surprised').mouthO).toBe(true)
    expect(faceFor('surprised').eyeScale).toBeGreaterThan(1.2)
    expect(faceFor('sleepy').eyeScale).toBeLessThan(0.5)
    expect(faceFor('proud').mouthCurve).toBeGreaterThan(0.5)
    expect(faceFor('thoughtful').gazeY).toBeLessThan(0)
    expect(resolveState('idle', 'proud')).toBe('proud')
    expect(resolveState('idle', null, { typing: true })).toBe('curious')
    expect(resolveState('idle', null, { hour: 23 })).toBe('sleepy')
    expect(resolveState('idle', null, { hour: 14 })).toBe('idle')
    expect(resolveState('speaking', null, { hour: 2 })).toBe('speaking')
    expect(milestoneReached(20, 52)).toBe(50)
    expect(milestoneReached(50, 60)).toBeNull()
    expect(milestoneReached(99, 100)).toBe(100)
  })

  it('renders the surprised mouth, the sleepy z and the milestone pulse', async () => {
    const { cleanup } = await import('@testing-library/react')
    cleanup()
    const { container } = render(<Avatar state="sleepy" milestone={50} />)
    expect(container.querySelector('text')?.textContent).toBe('z')
    expect(screen.getByTestId('milestone')).toBeTruthy()
    expect(container.querySelector('svg')?.getAttribute('aria-label')).toContain('sleepy')
    cleanup()
    const { container: c2 } = render(<Avatar state="surprised" />)
    const mouth = [...c2.querySelectorAll('path')].find((p) => p.getAttribute('fill') === '#5a2a3a')
    expect(mouth).toBeTruthy()
    cleanup()
  })
})
