import { useEffect, useRef, useState } from 'react'
import { getTheme, setTheme, type Theme } from './lib/theme'
import { useReminders } from './lib/reminders'
import { useApp } from './lib/app'
import type { Key } from './lib/i18n'
import { Unlock } from './pages/Unlock'
import { Home } from './pages/Home'
import { Journal } from './pages/Journal'
import { Memory } from './pages/Memory'
import { Goals } from './pages/Goals'
import { Growth } from './pages/Growth'
import { DataHealth } from './pages/DataHealth'
import { Onboarding } from './pages/Onboarding'
import { Dataset } from './pages/Dataset'
import { Interview } from './pages/Interview'
import { Opinions } from './pages/Opinions'
import { Practice } from './pages/Practice'
import { LifeStory } from './pages/LifeStory'
import { People } from './pages/People'
import { ImportPage } from './pages/Import'
import { TwinTest } from './pages/TwinTest'
import { Vault } from './pages/Vault'
import { SettingsPage } from './pages/Settings'
import { Shortcuts } from './components/Shortcuts'
import { SearchPalette } from './components/SearchPalette'
import { CaptureNote } from './components/CaptureNote'

const PAGES = [
  'home',
  'journal',
  'memory',
  'people',
  'goals',
  'dataset',
  'interview',
  'lifestory',
  'opinions',
  'practice',
  'import',
  'twin',
  'growth',
  'health',
  'vault',
  'settings',
] as const
type Page = (typeof PAGES)[number]

// 17 pages in 4 groups, so the bar stays short (Phase 4 spec 6).
const NAV: (Page | { group: string; pages: Page[] })[] = [
  'home',
  'journal',
  { group: 'capture', pages: ['interview', 'lifestory', 'opinions', 'practice', 'import'] },
  { group: 'me', pages: ['memory', 'people', 'goals'] },
  { group: 'dataset', pages: ['dataset', 'health', 'twin', 'growth'] },
  'vault',
  'settings',
]

function NavLink({ p, page, label }: { p: Page; page: Page; label: string }) {
  return (
    <a
      href={`#/${p}`}
      aria-current={page === p ? 'page' : undefined}
      className={`px-3 py-1.5 rounded-lg text-sm ${page === p ? 'bg-accent-100 text-accent-900 dark:bg-accent-900 dark:text-accent-100' : 'hover:bg-steel-950/5 dark:hover:bg-white/10'}`}
    >
      {label}
    </a>
  )
}

function NavGroup({ label, pages, page }: { label: string; pages: Page[]; page: Page }) {
  const { t } = useApp()
  const ref = useRef<HTMLDetailsElement>(null)
  const active = pages.includes(page)
  useEffect(() => {
    if (ref.current) ref.current.open = false
  }, [page])
  useEffect(() => {
    const close = (e: MouseEvent | KeyboardEvent) => {
      const d = ref.current
      if (!d?.open) return
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !d.contains(e.target as Node)) d.open = false
    }
    document.addEventListener('click', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('click', close)
      document.removeEventListener('keydown', close)
    }
  }, [])
  return (
    <details ref={ref} className="relative">
      <summary
        className={`list-none cursor-pointer px-3 py-1.5 rounded-lg text-sm ${active ? 'bg-accent-100 text-accent-900 dark:bg-accent-900 dark:text-accent-100' : 'hover:bg-steel-950/5 dark:hover:bg-white/10'}`}
      >
        {label} ▾
      </summary>
      <div className="md:absolute md:z-30 md:mt-1 md:min-w-44 md:shadow-lg flex flex-col gap-1 p-1 md:rounded-xl md:border md:border-[var(--color-line)] md:bg-[var(--color-card)] pl-4 md:pl-1">
        {pages.map((p) => (
          <NavLink key={p} p={p} page={page} label={t(`nav.${p}` as Key)} />
        ))}
      </div>
    </details>
  )
}

function ThemeButton() {
  const { t } = useApp()
  const [theme, set] = useState<Theme>(getTheme)
  const next: Record<Theme, Theme> = { system: 'light', light: 'dark', dark: 'system' }
  const icon = { system: '🖥', light: '☀️', dark: '🌙' }[theme]
  return (
    <button
      type="button"
      className="btn text-sm"
      aria-label={t('theme.label', { mode: t(`theme.${theme}` as Key) })}
      title={t('theme.label', { mode: t(`theme.${theme}` as Key) })}
      onClick={() => {
        setTheme(next[theme])
        set(next[theme])
      }}
    >
      {icon}
    </button>
  )
}

function pageFromHash(): Page {
  const h = window.location.hash.replace('#/', '') as Page
  return PAGES.includes(h) ? h : 'home'
}

export default function App() {
  const { status, t, lock, settings } = useApp()
  const [tourDone, setTourDone] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [page, setPage] = useState<Page>(pageFromHash)
  useReminders(!!status?.unlocked)

  useEffect(() => {
    const onHash = () => {
      setPage(pageFromHash())
      setMenuOpen(false)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  if (!status) return <p className="p-8 muted">{t('common.loading')}</p>
  if (!status.unlocked) return <Unlock />
  if (settings && settings.onboarding_done === false && !tourDone)
    return <Onboarding onDone={() => setTourDone(true)} />

  return (
    <div className="min-h-screen flex flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-[var(--color-card)] focus:p-2 focus:shadow"
      >
        {t('a11y.skip')}
      </a>
      <Shortcuts />
      <SearchPalette />
      <header className="border-b border-[var(--color-line)] bg-[var(--color-card)]">
        <nav className="max-w-5xl mx-auto flex flex-wrap items-center gap-1 px-4 py-2" aria-label={t('a11y.mainNav')}>
          <span className="font-semibold mr-3">{t('appName')}</span>
          <button
            type="button"
            className="btn text-sm md:hidden ml-auto"
            aria-expanded={menuOpen}
            aria-controls="main-menu"
            onClick={() => setMenuOpen((o) => !o)}
          >
            ☰ {t('nav.menu')}
          </button>
          <div
            id="main-menu"
            className={`${menuOpen ? 'flex' : 'hidden'} md:flex w-full md:w-auto flex-col md:flex-row md:items-center gap-1`}
          >
            {NAV.map((item) =>
              typeof item === 'string' ? (
                <NavLink key={item} p={item} page={page} label={t(`nav.${item}` as Key)} />
              ) : (
                <NavGroup key={item.group} label={t(`nav.group.${item.group}` as Key)} pages={item.pages} page={page} />
              ),
            )}
          </div>
          <div className="ml-auto flex gap-1">
            <ThemeButton />
            <button
              className="btn text-sm"
              onClick={() => window.dispatchEvent(new KeyboardEvent('keydown', { key: '?' }))}
              aria-label={t('shortcuts.title')}
              title={t('shortcuts.title')}
            >
              ?
            </button>
            <button className="btn text-sm" onClick={() => lock()} aria-label={t('nav.lock')}>
              🔒 {t('nav.lock')}
            </button>
          </div>
        </nav>
      </header>
      <CaptureNote />
      <main id="main" tabIndex={-1} className="flex-1 w-full max-w-5xl mx-auto p-4 focus:outline-none">
        {page === 'home' && <Home />}
        {page === 'journal' && <Journal />}
        {page === 'memory' && <Memory />}
        {page === 'people' && <People />}
        {page === 'goals' && <Goals />}
        {page === 'dataset' && <Dataset />}
        {page === 'interview' && <Interview />}
        {page === 'opinions' && <Opinions />}
        {page === 'practice' && <Practice />}
        {page === 'lifestory' && <LifeStory />}
        {page === 'import' && <ImportPage />}
        {page === 'twin' && <TwinTest />}
        {page === 'growth' && <Growth />}
        {page === 'health' && <DataHealth />}
        {page === 'vault' && <Vault />}
        {page === 'settings' && <SettingsPage />}
      </main>
    </div>
  )
}
