import { useEffect, useState } from 'react'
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

function pageFromHash(): Page {
  const h = window.location.hash.replace('#/', '') as Page
  return PAGES.includes(h) ? h : 'home'
}

export default function App() {
  const { status, t, lock, settings } = useApp()
  const [tourDone, setTourDone] = useState(false)
  const [page, setPage] = useState<Page>(pageFromHash)
  useReminders(!!status?.unlocked)

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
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
          {PAGES.map((p) => (
            <a
              key={p}
              href={`#/${p}`}
              aria-current={page === p ? 'page' : undefined}
              className={`px-3 py-1.5 rounded-lg text-sm ${page === p ? 'bg-indigo-100 text-indigo-900 dark:bg-indigo-900 dark:text-indigo-100' : 'hover:bg-black/5'}`}
            >
              {t(`nav.${p}` as Key)}
            </a>
          ))}
          <div className="ml-auto flex gap-1">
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
