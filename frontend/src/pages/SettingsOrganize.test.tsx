import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MotionGlobalConfig } from 'framer-motion'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { UIProvider } from '../components/ui'
import { AppProvider } from '../lib/app'
import { OrganizeSettings } from './SettingsOrganize'

const SUGGESTIONS = [
  { id: 'f1', file_id: 1, doc_type: 'payslip', group: 'Finance/Payslips/2026', root: '/home/alex/Dokumente',
    from: 'scan_001.pdf', to: 'Finance/Payslips/2026/2026-03 Lohnabrechnung.pdf', moves: true, renames: true },
  { id: 'f2', file_id: 2, doc_type: 'payslip', group: 'Finance/Payslips/2026', root: '/home/alex/Dokumente',
    from: 'Lohn Feb Alex.pdf', to: 'Finance/Payslips/2026/Lohn Feb Alex.pdf', moves: true, renames: false },
] // prettier-ignore
const calls: { url: string; body?: string }[] = []

beforeAll(() => {
  MotionGlobalConfig.skipAnimations = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, body: init?.body as string | undefined })
      if (url.endsWith('/api/files/organize'))
        return new Response(JSON.stringify({ suggestions: SUGGESTIONS, last_run: null }))
      if (url.endsWith('/apply')) return new Response(JSON.stringify({ run_id: 1, done: 1, skipped: [] }))
      return new Response(JSON.stringify({ initialized: true, unlocked: true }))
    }),
  )
})
afterEach(cleanup)

describe('OrganizeSettings', () => {
  it('groups suggestions, previews from → to, and applies only the picked ids', async () => {
    render(
      <AppProvider>
        <UIProvider>
          <OrganizeSettings />
        </UIProvider>
      </AppProvider>,
    )
    const group = await screen.findByRole('checkbox', { name: /Move 2 × payslip to Finance\/Payslips\/2026/ })
    expect(group).toBeChecked()
    expect(screen.getByText(/2026-03 Lohnabrechnung\.pdf/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: /Lohn Feb Alex\.pdf/ }))
    expect(group).not.toBeChecked()
    expect((group as HTMLInputElement).indeterminate).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Apply 1 selected' }))
    const dialog = await screen.findByRole('dialog', { hidden: true })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Apply 1 selected', hidden: true }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/apply'))).toBe(true))
    const sent = JSON.parse(calls.find((c) => c.url.endsWith('/apply'))!.body!)
    expect(sent).toEqual({ ids: ['f1'] })
  })
})
