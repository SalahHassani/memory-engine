import { useEffect, useState } from 'react'
import { getTheme, setTheme, type Theme } from './lib/theme'
import { useReminders } from './lib/reminders'
import { useApp } from './lib/app'
import type { Key } from './lib/i18n'
import { Unlock } from './pages/Unlock'
import { Home } from './pages/Home'
import { Journal } from './pages/Journal'
import { Memory } from './pages/Memory'
import { Goals } from './pages/Goals'
import { Insights } from './pages/Insights'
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
import { Dialog } from './components/ui'
import { LOCK_NOW, openSearch } from './lib/events'

const PAGES = [
  'home',
  'journal',
  'memory',
  'people',
  'goals',
  'insights',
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
  { group: 'me', pages: ['insights', 'memory', 'people', 'goals'] },
  { group: 'dataset', pages: ['dataset', 'health', 'twin', 'growth'] },
  'vault',
  'settings',
]

function NavLink({ p, page, label, icon }: { p: Page; page: Page; label: string; icon?: string }) {
  return (
    <a href={`#/${p}`} aria-current={page === p ? 'page' : undefined} className="nav-link">
      {icon && (
        <span aria-hidden className="nav-icon">
          {icon}
        </span>
      )}
      {label}
    </a>
  )
}

const ICON: Partial<Record<Page, string>> = { home: '🏠', journal: '📓', vault: '🔐', settings: '⚙️' }

/** The full navigation: every page visible, grouped (no hidden dropdowns). */
function NavList({ page }: { page: Page }) {
  const { t } = useApp()
  return (
    <div className="flex flex-col gap-0.5">
      {NAV.map((item) =>
        typeof item === 'string' ? (
          <NavLink key={item} p={item} page={page} icon={ICON[item]} label={t(`nav.${item}` as Key)} />
        ) : (
          <div key={item.group} className="nav-group" role="group" aria-labelledby={`nav-g-${item.group}`}>
            <p id={`nav-g-${item.group}`} className="nav-group-label">
              {t(`nav.group.${item.group}` as Key)}
            </p>
            {item.pages.map((p) => (
              <NavLink key={p} p={p} page={page} label={t(`nav.${p}` as Key)} />
            ))}
          </div>
        ),
      )}
    </div>
  )
}

function SearchButton({ compact = false }: { compact?: boolean }) {
  const { t } = useApp()
  return (
    <button
      type="button"
      className={compact ? 'bottom-item' : 'search-button'}
      onClick={openSearch}
      aria-label={t('search.open')}
    >
      <span aria-hidden>🔎</span>
      <span className={compact ? '' : 'flex-1 text-left'}>{t('search.short')}</span>
      {!compact && <kbd className="kbd">Ctrl K</kbd>}
    </button>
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
      className="btn btn-quiet btn-sm"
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
  // '#/settings/privacy' → 'settings' (the rest is for the page itself)
  const h = window.location.hash.replace('#/', '').split('/')[0] as Page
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

  useEffect(() => {
    const onLock = () => void lock()
    window.addEventListener(LOCK_NOW, onLock)
    return () => window.removeEventListener(LOCK_NOW, onLock)
  }, [lock])

  if (!status) return <p className="p-8 muted">{t('common.loading')}</p>
  if (!status.unlocked) return <Unlock />
  if (settings && settings.onboarding_done === false && !tourDone)
    return <Onboarding onDone={() => setTourDone(true)} />

  return (
    <div className="app-shell">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-[var(--color-card)] focus:p-2 focus:shadow"
      >
        {t('a11y.skip')}
      </a>
      <Shortcuts />
      <SearchPalette />
      <aside className="sidebar" aria-label={t('a11y.mainNav')}>
        <nav aria-label={t('a11y.mainNav')} className="flex flex-1 flex-col gap-3 overflow-y-auto p-3">
          <a href="#/home" className="px-2 pt-1 text-[0.95rem] font-semibold tracking-tight">
            {t('appName')}
          </a>
          <SearchButton />
          <NavList page={page} />
        </nav>
        <div className="flex items-center gap-1 border-t border-[var(--color-line)] p-3">
          <ThemeButton />
          <button
            className="btn btn-quiet btn-sm"
            onClick={() => window.dispatchEvent(new KeyboardEvent('keydown', { key: '?' }))}
            aria-label={t('shortcuts.title')}
            title={t('shortcuts.title')}
          >
            ?
          </button>
          <button className="btn btn-sm ml-auto" onClick={() => lock()}>
            🔒 {t('nav.lock')}
          </button>
        </div>
      </aside>
      <header className="topbar">
        <a href="#/home" className="font-semibold tracking-tight">
          {t('appName')}
        </a>
        <button className="btn btn-sm ml-auto" onClick={() => lock()}>
          🔒 {t('nav.lock')}
        </button>
      </header>
      <nav className="bottombar" aria-label={t('nav.quick')}>
        <a href="#/home" className="bottom-item" aria-current={page === 'home' ? 'page' : undefined}>
          <span aria-hidden>🏠</span>
          {t('nav.home')}
        </a>
        <a href="#/journal" className="bottom-item" aria-current={page === 'journal' ? 'page' : undefined}>
          <span aria-hidden>📓</span>
          {t('nav.journal')}
        </a>
        <SearchButton compact />
        <button type="button" className="bottom-item" aria-haspopup="dialog" onClick={() => setMenuOpen(true)}>
          <span aria-hidden>☰</span>
          {t('nav.more')}
        </button>
      </nav>
      <Dialog open={menuOpen} onClose={() => setMenuOpen(false)} title={t('nav.menu')} sheet>
        <nav aria-label={t('a11y.mainNav')} className="max-h-[60vh] overflow-y-auto">
          <NavList page={page} />
        </nav>
        <div className="flex items-center gap-1 border-t border-[var(--color-line)] pt-3">
          <ThemeButton />
          <button className="btn btn-sm ml-auto" onClick={() => setMenuOpen(false)}>
            {t('ui.close')}
          </button>
        </div>
      </Dialog>
      <CaptureNote />
      <main id="main" tabIndex={-1} className="app-main focus:outline-none">
        {page === 'home' && <Home />}
        {page === 'journal' && <Journal />}
        {page === 'memory' && <Memory />}
        {page === 'people' && <People />}
        {page === 'goals' && <Goals />}
        {page === 'insights' && <Insights />}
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
