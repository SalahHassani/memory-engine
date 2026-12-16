import { useEffect } from 'react'
import { api } from './api'

export type ReminderSettings = {
  enabled: boolean
  morning: string | null
  evening: string | null
  weekly: string | null
  quiet_days: number[]
  language?: string
}

/** Desktop notifications while the app is open (browser Notification API, local only).
 * The server decides what is due (shared with the autostart helper, max 2 a day) and
 * returns only a generic text like "Time for your evening reflection". */
export function useReminders(active: boolean, intervalMs = 60_000) {
  useEffect(() => {
    if (!active || typeof Notification === 'undefined') return
    const tick = async () => {
      if (Notification.permission !== 'granted') return
      try {
        const r = await api.get<{ reminder: { slot: string; text: string } | null }>('/api/reminders/due')
        if (r.reminder) new Notification('Memory Engine', { body: r.reminder.text, tag: r.reminder.slot })
      } catch {
        /* locked or offline: try again next minute */
      }
    }
    tick()
    const id = window.setInterval(tick, intervalMs)
    return () => window.clearInterval(id)
  }, [active, intervalMs])
}
