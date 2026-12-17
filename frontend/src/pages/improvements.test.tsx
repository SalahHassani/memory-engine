import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { passphraseStrength } from '../lib/strength'
import { Unlock } from './Unlock'
import { Home } from './Home'
import { ChangePassphrase } from './SettingsSecurity'
import { CostDashboard } from '../components/CostDashboard'
import { Shortcuts } from '../components/Shortcuts'

type Handler = (url: string, method: string, body: Record<string, unknown> | null) => unknown

function mockApi(handler: Handler) {
  const calls: [string, string, Record<string, unknown> | null][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      const out = handler(url, method, body)
      if (out instanceof Response) return out
      return new Response(JSON.stringify(out ?? {}), { status: 200 })
    }),
  )
  return calls
}

const wrap = (ui: React.ReactNode) => render(<AppProvider>{ui}</AppProvider>)
const session = { unlocked: true, csrf: 'c', has_api_key: true }

describe('Phase 1 improvements', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    window.location.hash = ''
  })

  it('rates passphrases: short or common is weak, several words are strong', () => {
    expect(passphraseStrength('password123').score).toBe(0)
    expect(passphraseStrength('aaaaaaaaaaaa').score).toBe(0)
    expect(passphraseStrength('Tr0ub4dor&3x').score).toBeGreaterThanOrEqual(2)
    expect(passphraseStrength('correct horse battery staple').score).toBeGreaterThanOrEqual(3)
    expect(passphraseStrength('').score).toBe(0)
  })

  it('shows a strength meter at setup and offers a recovery kit before entering', async () => {
    const calls = mockApi((url) => {
      if (url === '/api/auth/status') return { initialized: false, unlocked: false }
      if (url === '/api/auth/setup') return session
      if (url === '/api/settings/recovery') return { code: 'ABCDE-FGHJK-MNPQR-STVWX-YZ012-34567' }
    })
    wrap(<Unlock />)
    const pass = await screen.findByLabelText(/Create a passphrase/)
    fireEvent.change(pass, { target: { value: 'abc' } })
    expect(screen.getByText(/too weak/)).toBeInTheDocument()
    fireEvent.change(pass, { target: { value: 'correct horse battery staple' } })
    expect(screen.getByText(/strong/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Repeat passphrase'), { target: { value: 'correct horse battery staple' } })
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Create my encrypted space/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Create recovery code' }))
    expect(await screen.findByText('ABCDE-FGHJK-MNPQR-STVWX-YZ012-34567')).toBeInTheDocument()
    expect(calls).toContainEqual(['POST', '/api/settings/recovery', { passphrase: 'correct horse battery staple' }])
    const done = screen.getByRole('button', { name: 'Done' })
    expect(done).toBeDisabled()
    fireEvent.click(screen.getByLabelText(/put it somewhere safe/))
    expect(done).toBeEnabled()
  })

  it('unlocks with the recovery code and a new passphrase', async () => {
    const calls = mockApi((url) => {
      if (url === '/api/auth/status') return { initialized: true, unlocked: false, recovery_available: true }
      if (url === '/api/auth/recover') return session
    })
    wrap(<Unlock />)
    fireEvent.click(await screen.findByRole('button', { name: /Use your recovery code/ }))
    fireEvent.change(screen.getByLabelText('Recovery code'), { target: { value: 'abcde fghjk' } })
    fireEvent.change(screen.getByLabelText('New passphrase'), { target: { value: 'a new long passphrase' } })
    fireEvent.change(screen.getByLabelText('Repeat passphrase'), { target: { value: 'a new long passphrase' } })
    fireEvent.click(screen.getByRole('button', { name: /Unlock and set new passphrase/ }))
    await waitFor(() =>
      expect(calls).toContainEqual([
        'POST',
        '/api/auth/recover',
        { code: 'abcde fghjk', new_passphrase: 'a new long passphrase' },
      ]),
    )
  })

  it('changes the passphrase', async () => {
    const calls = mockApi((url) => (url === '/api/settings/passphrase' ? { recovery_still_works: true } : {}))
    wrap(<ChangePassphrase />)
    fireEvent.change(screen.getByLabelText('Current passphrase'), { target: { value: 'old passphrase 1' } })
    fireEvent.change(screen.getByLabelText('New passphrase'), { target: { value: 'new passphrase 22' } })
    fireEvent.change(screen.getByLabelText('Repeat passphrase'), { target: { value: 'new passphrase 22' } })
    fireEvent.click(screen.getByRole('button', { name: 'Change passphrase' }))
    expect(await screen.findByText(/Your recovery code still works/)).toBeInTheDocument()
    expect(calls).toContainEqual([
      'POST',
      '/api/settings/passphrase',
      { old_passphrase: 'old passphrase 1', new_passphrase: 'new passphrase 22' },
    ])
  })

  it('home: backup reminder, offline badge and a confirmable memory correction', async () => {
    const calls = mockApi((url, method) => {
      if (url === '/api/settings/backup-status')
        return { last_backup_at: null, days_since: null, due: true, every_days: 7 }
      if (url === '/api/chat')
        return {
          conversation_id: 1,
          reply: "Hamburg now? I'll update that once you confirm.",
          mood: 'curious',
          used_memories: [
            { id: 'fact:4', kind: 'fact', text: 'me lives in Munich', date: null, source_entry_id: null },
          ],
          help: null,
          offline: true,
          correction: { fact_id: 4, old: 'me lives in Munich', new: 'me lives in Hamburg', new_object: 'Hamburg' },
        }
      if (method === 'PATCH') return { id: 4, object: 'Hamburg' }
      return { initialized: true, unlocked: false }
    })
    wrap(<Home />)
    expect(await screen.findByText(/weekly encrypted backup/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Say something|Type/i), {
      target: { value: "That's wrong, I live in Hamburg" },
    })
    fireEvent.submit(screen.getByLabelText(/Say something|Type/i).closest('form')!)
    expect(await screen.findByText(/Offline: local model/)).toBeInTheDocument()
    expect(screen.getByText('Update this memory?')).toBeInTheDocument()
    expect(calls.some(([m]) => m === 'PATCH')).toBe(false) // nothing changes before the confirm
    fireEvent.click(screen.getByRole('button', { name: 'Yes, update it' }))
    expect(await screen.findByText('Memory updated.')).toBeInTheDocument()
    expect(calls).toContainEqual(['PATCH', '/api/facts/4', { object: 'Hamburg' }])
    fireEvent.click(screen.getByRole('button', { name: 'Remind me next week' }))
    await waitFor(() => expect(calls.some(([, u]) => u === '/api/settings/backup-status/snooze')).toBe(true))
  })

  it('cost dashboard shows totals, a chart with a table view and features', async () => {
    const by_day = Array.from({ length: 30 }, (_, i) => ({
      day: `2026-11-${String(i + 1).padStart(2, '0')}`,
      eur: i === 29 ? 0.012 : 0,
      tokens: i === 29 ? 1800 : 0,
    }))
    mockApi((url) =>
      url.startsWith('/api/settings/costs')
        ? {
            days: 30,
            today_eur: 0.012,
            month_eur: 0.2,
            period_eur: 0.3,
            daily_cap_eur: 1,
            local_tokens: 1100,
            saved_month_eur: 0.05,
            open_batches: 1,
            on_battery: true,
            by_day,
            by_feature: [{ feature: 'chat', eur: 0.01, tokens: 1200, requests: 2, local_requests: 0 }],
            by_month: [],
          }
        : {},
    )
    wrap(<CostDashboard />)
    expect(await screen.findByRole('img', { name: /Cost per day over the last 30 days/ })).toBeInTheDocument()
    expect(screen.getByText('chat')).toBeInTheDocument()
    expect(screen.getByText(/Saved this month/)).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(
      '1 batch(es) waiting for results · On battery: heavy jobs wait',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Show as table' }))
    expect(screen.getByRole('table', { name: 'Cost per day' })).toBeInTheDocument()
  })

  it('keyboard: g then a letter opens a page, ? shows the list', async () => {
    mockApi(() => ({ initialized: true, unlocked: false }))
    wrap(<Shortcuts />)
    fireEvent.keyDown(window, { key: 'g' })
    fireEvent.keyDown(window, { key: 'd' })
    expect(window.location.hash).toBe('#/dataset')
    fireEvent.keyDown(window, { key: '?' })
    expect(await screen.findByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })
})
