import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App'
import { Capture } from './pages/Capture'
import { AppProvider } from './lib/app'
import { applyTheme, watchSystemTheme } from './lib/theme'

applyTheme()
watchSystemTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppProvider>{window.location.pathname === '/capture' ? <Capture /> : <App />}</AppProvider>
  </StrictMode>,
)
