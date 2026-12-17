import { createContext, useContext } from 'react'

export const GROUPS = ['ai', 'privacy', 'files', 'look', 'data'] as const
export type Group = (typeof GROUPS)[number]

/** Which Settings sections are shown: one group at a time, or every match for a search.
 *  Default (no provider, e.g. in tests): everything is shown. */
export const SettingsFilter = createContext<{ group: Group | null; query: string }>({ group: null, query: '' })
export const useSettingsFilter = () => useContext(SettingsFilter)

/** '#/settings/privacy' opens that group (the desktop tray links to the guard this way). */
export function groupFromHash(hash: string): Group {
  const g = hash.split('/')[2] as Group | undefined
  return g && GROUPS.includes(g) ? g : 'ai'
}

export const normalize = (s: string) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')

export function sectionVisible(f: { group: Group | null; query: string }, group: Group, text: string) {
  const q = normalize(f.query.trim())
  if (q) return q.split(/\s+/).every((w) => normalize(text).includes(w))
  return f.group === null || f.group === group
}
