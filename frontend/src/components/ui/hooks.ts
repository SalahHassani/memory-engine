import { createContext, useContext } from 'react'

export type ConfirmOptions = { title: string; body?: string; confirmLabel: string; danger?: boolean }
export type Ask = (o: ConfirmOptions) => Promise<boolean>
export const ConfirmCtx = createContext<Ask | null>(null)

/** `const confirm = useConfirm(); if (await confirm({...})) …` — replaces window.confirm. */
export function useConfirm(): Ask {
  const ask = useContext(ConfirmCtx)
  if (!ask) throw new Error('useConfirm needs <UIProvider>')
  return ask
}

export type Tone = 'info' | 'success' | 'error'
export type ToastAction = { label: string; run: () => void }
export type Show = (text: string, o?: { tone?: Tone; action?: ToastAction; ms?: number }) => void
export const ToastCtx = createContext<Show | null>(null)

/** Short, polite notices ("Entry saved"). */
export function useToast(): Show {
  const show = useContext(ToastCtx)
  if (!show) throw new Error('useToast needs <UIProvider>')
  return show
}
