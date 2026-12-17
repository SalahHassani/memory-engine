import '@fontsource-variable/noto-sans'
import '@fontsource/noto-sans-mono/400.css'
import { StrictMode, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App'
import { Capture } from './pages/Capture'
import { AppProvider } from './lib/app'
import { UIProvider } from './components/ui/UIProvider'
import { applyTheme, watchSystemTheme } from './lib/theme'

applyTheme()
watchSystemTheme()

// Development-only token page; the import is removed from production builds.
const DevTokens = import.meta.env.DEV ? lazy(() => import('./dev/DevTokens')) : null
const devTokens = DevTokens && window.location.hash === '#/dev/tokens'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {devTokens && DevTokens ? (
      <Suspense>
        <DevTokens />
      </Suspense>
    ) : (
      <AppProvider>
        <UIProvider>{window.location.pathname === '/capture' ? <Capture /> : <App />}</UIProvider>
      </AppProvider>
    )}
  </StrictMode>,
)
