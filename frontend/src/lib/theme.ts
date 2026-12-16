// Dark/light mode (Phase 4 spec 6): follows the system, can be overridden. The choice is a
// UI preference only, kept in localStorage like the UI language.
export type Theme = 'system' | 'light' | 'dark'
const KEY = 'me.theme'

export function getTheme(): Theme {
  const v = localStorage.getItem(KEY)
  return v === 'light' || v === 'dark' ? v : 'system'
}

export function resolve(theme: Theme): 'light' | 'dark' {
  if (theme !== 'system') return theme
  return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function applyTheme(theme: Theme = getTheme()) {
  document.documentElement.dataset.theme = resolve(theme)
}

export function setTheme(theme: Theme) {
  if (theme === 'system') localStorage.removeItem(KEY)
  else localStorage.setItem(KEY, theme)
  applyTheme(theme)
}

export function watchSystemTheme(): () => void {
  if (typeof matchMedia !== 'function') return () => {}
  const mq = matchMedia('(prefers-color-scheme: dark)')
  const on = () => getTheme() === 'system' && applyTheme('system')
  mq.addEventListener?.('change', on)
  return () => mq.removeEventListener?.('change', on)
}
