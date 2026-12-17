import type { ReactNode } from 'react'
import { ConfirmProvider } from './Dialog'
import { ToastProvider } from './Toast'

/** Mount once inside <AppProvider>: confirm dialogs and toasts for the whole app. */
export function UIProvider({ children }: { children: ReactNode }) {
  return (
    <ToastProvider>
      <ConfirmProvider>{children}</ConfirmProvider>
    </ToastProvider>
  )
}
