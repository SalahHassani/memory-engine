import { cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { useReminders } from '../lib/reminders'
import { ReminderSettings } from '../components/ReminderSettings'

type Call = [string, string, Record<string, unknown> | null]

function mockApi(routes: Record<string, unknown>) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : null
      calls.push([method, url, body])
      return new Response(JSON.stringify(routes[`${method} ${url}`] ?? body ?? {}), { status: 200 })
    }),
  )
  return calls
}

describe('Local reminders', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a desktop notification with only the generic text from the server', async () => {
    mockApi({ 'GET /api/reminders/due': { reminder: { slot: 'evening', text: 'Time for your evening reflection' } } })
    const shown: [string, NotificationOptions | undefined][] = []
    class FakeNotification {
      static permission = 'granted'
      constructor(title: string, opts?: NotificationOptions) {
        shown.push([title, opts])
      }
    }
    vi.stubGlobal('Notification', FakeNotification)
    renderHook(() => useReminders(true))
    await waitFor(() => expect(shown).toHaveLength(1))
    expect(shown[0]).toEqual(['Memory Engine', { body: 'Time for your evening reflection', tag: 'evening' }])
  })

  it('does nothing while locked', async () => {
    const calls = mockApi({})
    vi.stubGlobal('Notification', { permission: 'granted' })
    renderHook(() => useReminders(false))
    await new Promise((r) => setTimeout(r, 20))
    expect(calls.filter(([, u]) => u === '/api/reminders/due')).toHaveLength(0)
  })

  it('settings: turning reminders on asks for permission and saves times and quiet days', async () => {
    const calls = mockApi({
      'GET /api/reminders': { enabled: false, morning: '08:00', evening: '20:00', weekly: '18:00', quiet_days: [] },
    })
    const requestPermission = vi.fn(async () => 'granted')
    vi.stubGlobal('Notification', { permission: 'default', requestPermission })
    render(
      <AppProvider>
        <ReminderSettings />
      </AppProvider>,
    )
    fireEvent.click(await screen.findByLabelText(/Remind me/))
    await waitFor(() => expect(requestPermission).toHaveBeenCalled())
    await waitFor(() => expect(calls.some(([m, , b]) => m === 'PUT' && b?.enabled === true)).toBe(true))
    fireEvent.click(screen.getByLabelText('Sat'))
    await waitFor(() =>
      expect(calls.some(([m, , b]) => m === 'PUT' && JSON.stringify(b?.quiet_days) === '[5]')).toBe(true),
    )
  })
})
