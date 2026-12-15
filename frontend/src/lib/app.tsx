import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, setCsrf, type Settings } from './api'
import { translate, type Key, type Lang } from './i18n'

export type Status = {
  initialized: boolean
  unlocked: boolean
  csrf?: string
  settings?: Settings
  has_api_key?: boolean
  recovery_available?: boolean
}

type Ctx = {
  status: Status | null
  settings: Settings | null
  hasApiKey: boolean
  lang: Lang
  t: (k: Key, vars?: Record<string, string | number>) => string
  refresh: () => Promise<void>
  onUnlocked: (s: Status) => void
  setSettings: (s: Settings) => void
  setHasApiKey: (v: boolean) => void
  setLang: (l: Lang) => void
  lock: () => Promise<void>
}

const AppCtx = createContext<Ctx | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [hasApiKey, setHasApiKey] = useState(false)
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem('me.lang') as Lang) || 'en')

  const setLang = useCallback((l: Lang) => {
    setLangState(l)
    localStorage.setItem('me.lang', l) // UI language only; no personal data in localStorage
  }, [])

  const onUnlocked = useCallback(
    (s: Status) => {
      if (s.csrf) setCsrf(s.csrf)
      if (s.settings) {
        setSettings(s.settings)
        setLang(s.settings.language)
      }
      setHasApiKey(!!s.has_api_key)
      setStatus({ initialized: true, unlocked: true })
    },
    [setLang],
  )

  const refresh = useCallback(async () => {
    const s = await api.get<Status>('/api/auth/status')
    if (s.unlocked) onUnlocked(s)
    else {
      setSettings(null)
      setStatus(s)
    }
  }, [onUnlocked])

  const lock = useCallback(async () => {
    try {
      await api.post('/api/auth/lock')
    } finally {
      setSettings(null)
      setStatus({ initialized: true, unlocked: false })
    }
  }, [])

  useEffect(() => {
    refresh().catch(() => setStatus({ initialized: false, unlocked: false }))
    const onLocked = () => setStatus((s) => (s ? { ...s, unlocked: false } : s))
    window.addEventListener('me:locked', onLocked)
    return () => window.removeEventListener('me:locked', onLocked)
  }, [refresh])

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.classList.toggle('large-text', !!settings?.large_text)
  }, [lang, settings?.large_text])

  const value = useMemo<Ctx>(
    () => ({
      status,
      settings,
      hasApiKey,
      lang,
      t: (k, vars) => translate(lang, k, vars),
      refresh,
      onUnlocked,
      setSettings,
      setHasApiKey,
      setLang,
      lock,
    }),
    [status, settings, hasApiKey, lang, refresh, onUnlocked, setLang, lock],
  )

  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>
}

export function useApp(): Ctx {
  const c = useContext(AppCtx)
  if (!c) throw new Error('useApp outside provider')
  return c
}
