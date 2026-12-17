import { describe, expect, it } from 'vitest'
import { groupFromHash, sectionVisible } from './settingsFilter'

describe('settings filter', () => {
  it('shows one group at a time', () => {
    expect(sectionVisible({ group: 'ai', query: '' }, 'ai', 'Anthropic API key')).toBe(true)
    expect(sectionVisible({ group: 'ai', query: '' }, 'data', 'Backup')).toBe(false)
  })
  it('search looks across all groups, every word must match, accents ignored', () => {
    expect(sectionVisible({ group: 'ai', query: 'backup' }, 'data', 'Backup export restore')).toBe(true)
    expect(sectionVisible({ group: 'ai', query: 'loschen alles' }, 'data', 'Alles löschen delete')).toBe(true)
    expect(sectionVisible({ group: 'ai', query: 'backup key' }, 'data', 'Backup export')).toBe(false)
  })
  it('without a filter everything is shown', () => {
    expect(sectionVisible({ group: null, query: '' }, 'privacy', 'Audit log')).toBe(true)
  })
  it('opens a group from the address (desktop tray link)', () => {
    expect(groupFromHash('#/settings/privacy')).toBe('privacy')
    expect(groupFromHash('#/settings')).toBe('ai')
    expect(groupFromHash('#/settings/nope')).toBe('ai')
  })
})
